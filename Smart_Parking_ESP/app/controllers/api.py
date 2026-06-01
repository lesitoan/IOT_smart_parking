from flask import Blueprint, jsonify, request
from app.models.member import MemberModel
from app.models.log import LogModel
from app.models.admin import AdminModel
from app.core.mqtt_client import publish_gate, get_gate_status, get_slots, get_fire_status, is_connected
from app.services.entry_exit_service import GATE_CLOSE_ACTION, GATE_OPEN_ACTION, get_scan_notifications

api_bp = Blueprint('api', __name__, url_prefix='/api')


# ── Auth ───────────────────────────────────────────────────────────────────
@api_bp.route('/login', methods=['POST'])
def login():
    data     = request.json
    username = data.get('username')
    password = data.get('password')

    if AdminModel.authenticate(username, password):
        return jsonify({"status": "success"})
    return jsonify({"status": "error"}), 401


# ── Gate control (MQTT) ────────────────────────────────────────────────────
@api_bp.route('/gate/<action>', methods=['POST'])
def gate_control(action):
    """
    POST /api/gate/open   → mở barie
    POST /api/gate/close  → đóng barie
    """
    if action not in ('open', 'close'):
        return jsonify({"status": "error", "msg": "action must be open or close"}), 400

    mqtt_action = GATE_OPEN_ACTION if action == 'open' else GATE_CLOSE_ACTION
    ok = publish_gate(mqtt_action)

    return jsonify({
        "status": "success" if ok else "mqtt_offline",
        "action": action,
        "mqtt_action": mqtt_action,
        "auto_close_scheduled": False,
        "mqtt_connected": is_connected()
    })


@api_bp.route('/scan/notifications', methods=['GET'])
def scan_notifications():
    try:
        after_id = int(request.args.get('after', 0))
    except (TypeError, ValueError):
        after_id = 0
    return jsonify(get_scan_notifications(after_id))


@api_bp.route('/gate/status', methods=['GET'])
def gate_status():
    """Trả về trạng thái cổng và kết nối MQTT."""
    return jsonify({
        "gate": get_gate_status(),
        "mqtt_connected": is_connected()
    })


@api_bp.route('/fire/status', methods=['GET'])
def fire_status():
    status = get_fire_status()
    return jsonify({
        "status": status,
        "alert": status == "alert",
        "mqtt_connected": is_connected()
    })


# ── Parking slots (MQTT + Firebase fallback) ───────────────────────────────
@api_bp.route('/slots', methods=['GET'])
def api_slots():
    """
    Ưu tiên dữ liệu MQTT realtime từ ESP32.
    Fallback sang Firebase nếu chưa có.
    """
    mqtt_slots = get_slots()

    if mqtt_slots:
        result = []
        for i, (key, status) in enumerate(sorted(mqtt_slots.items()), 1):
            result.append({
                "id":     key,
                "label":  f"O{str(i).zfill(2)}",
                "status": status   # "empty" | "occupied"
            })
        return jsonify(result)

    # Fallback: Firebase
    try:
        from firebase_admin import db
        data = db.reference('slots').get() or {}
        result = []
        for i, key in enumerate(sorted(data.keys()), 1):
            val = data[key]
            if isinstance(val, dict):
                status = val.get('status', 'empty')
            else:
                status = 'occupied' if val else 'empty'
            result.append({"id": key, "label": f"O{str(i).zfill(2)}", "status": status})
        return jsonify(result)
    except Exception:
        # Static fallback
        return jsonify([
            {"id": "slot1", "label": "O01", "status": "empty"},
            {"id": "slot2", "label": "O02", "status": "empty"},
            {"id": "slot3", "label": "O03", "status": "empty"},
            {"id": "slot4", "label": "O04", "status": "empty"},
        ])


# ── Parking history ────────────────────────────────────────────────────────
@api_bp.route('/history', methods=['GET'])
def api_history():
    try:
        plate = MemberModel.normalize_plate(request.args.get('plate', ''))
        return jsonify(LogModel.build_history_rows(plate or None))
    except Exception as e:
        print(f"History error: {e}")
        return jsonify([])


# ── Registered vehicles ─────────────────────────────────────────────────────
@api_bp.route('/vehicles', methods=['GET'])
def api_vehicles():
    try:
        vehicles = MemberModel.get_registered_vehicles()
        status_map = LogModel.get_vehicle_status_map()
        for vehicle in vehicles:
            vehicle['is_expired'] = MemberModel.is_vehicle_expired(vehicle)
            vehicle['parking_status'] = 'in' if vehicle.get('plate') in status_map else 'out'
        return jsonify(vehicles)
    except Exception as e:
        print(f"Vehicles error: {e}")
        return jsonify([])


@api_bp.route('/vehicles/register', methods=['POST'])
def register_vehicle():
    data = request.json or {}
    plate = data.get('plate', '')
    owner_name = str(data.get('owner_name', '')).strip()
    vehicle_name = str(data.get('vehicle_name', '')).strip()
    duration_months = data.get('duration_months', 1)

    if not plate or not owner_name or not vehicle_name:
        return jsonify({"status": "error", "msg": "plate, owner_name and vehicle_name are required"}), 400

    try:
        vehicle = MemberModel.add_registered_vehicle(plate, owner_name, vehicle_name, duration_months)
        return jsonify({"status": "success", "vehicle": vehicle})
    except ValueError as e:
        return jsonify({"status": "error", "msg": str(e)}), 400
    except Exception as e:
        print(f"Register vehicle error: {e}")
        return jsonify({"status": "error", "msg": str(e)}), 500


@api_bp.route('/vehicles/<plate>/history', methods=['GET'])
def vehicle_history(plate):
    normalized_plate = MemberModel.normalize_plate(plate)
    if not normalized_plate:
        return jsonify([])
    return jsonify(LogModel.get_vehicle_history(normalized_plate))


@api_bp.route('/vehicles/<plate>', methods=['DELETE'])
def delete_vehicle(plate):
    try:
        deleted = MemberModel.delete_registered_vehicle(plate)
        if not deleted:
            return jsonify({"status": "error", "msg": "Vehicle not found"}), 404
        return jsonify({"status": "success"})
    except ValueError as e:
        return jsonify({"status": "error", "msg": str(e)}), 400
    except Exception as e:
        print(f"Delete vehicle error: {e}")
        return jsonify({"status": "error", "msg": str(e)}), 500


# ── Plate check via HTTP API ─────────────────────────────────────────────────
@api_bp.route('/plate/check', methods=['POST'])
def plate_check():
    data = request.json or {}
    try:
        from app.services.entry_exit_service import process_plate_event
        result = process_plate_event(data)
        status_code = 200 if result.get('ok') else 400
        if result.get('reason') in ('not_registered', 'expired', 'parking_full', 'cooldown', 'duplicate_event'):
            status_code = 200
        return jsonify(result), status_code
    except Exception as e:
        print(f"Plate check error: {e}")
        return jsonify({"ok": False, "reason": "server_error", "msg": str(e), "gate_opened": False}), 500


@api_bp.route('/plate/entry', methods=['POST'])
def plate_entry():
    return plate_check()


# ── Member registration ────────────────────────────────────────────────────
@api_bp.route('/register', methods=['POST'])
def register():
    data = request.json or {}
    owner_name = data.get('owner_name') or data.get('name')
    vehicle_name = data.get('vehicle_name') or data.get('phone') or '---'
    plate = data.get('plate')
    duration_months = data.get('duration_months', 1)
    if owner_name and plate:
        vehicle = MemberModel.add_registered_vehicle(plate, owner_name, vehicle_name, duration_months)
        return jsonify({"status": "success", "vehicle": vehicle})
    return jsonify({"status": "error"}), 400


# ── Legacy log endpoint (giữ tương thích) ─────────────────────────────────
@api_bp.route('/logs', methods=['GET'])
def api_logs():
    filter_type = request.args.get('type', 'all')
    if filter_type == 'registered':
        data = MemberModel.get_all()
        if not data:
            return jsonify([])
        return jsonify([
            {"name": k, "phone": v.get('phone', '---'), "plate": v.get('plate', '---')}
            for k, v in data.items()
        ])
    all_logs = LogModel.get_all()
    if not all_logs:
        return jsonify([])
    all_logs.reverse()
    if filter_type == 'guest':
        return jsonify([l for l in all_logs if l.get('name') == 'Guest'])
    return jsonify(all_logs[:20])
