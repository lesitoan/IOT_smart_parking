from flask import Blueprint, jsonify, request
from app.models.member import MemberModel
from app.models.log import LogModel
from app.models.admin import AdminModel
from app.core.mqtt_client import publish_gate, get_gate_status, get_slots, is_connected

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

    ok = publish_gate(action)
    return jsonify({
        "status": "success" if ok else "mqtt_offline",
        "action": action,
        "mqtt_connected": is_connected()
    })


@api_bp.route('/gate/status', methods=['GET'])
def gate_status():
    """Trả về trạng thái cổng và kết nối MQTT."""
    return jsonify({
        "gate": get_gate_status(),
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
    """Lịch sử vào/ra theo dạng session: STT, BKS, thời gian vào, thời gian ra, trạng thái."""
    try:
        all_logs = LogModel.get_all()
        if not all_logs:
            return jsonify([])

        all_logs_sorted = sorted(all_logs, key=lambda x: x.get('time', ''))

        sessions_order = []
        sessions_map   = {}

        for log in all_logs_sorted:
            plate     = log.get('plate', '---')
            direction = log.get('direction', 'In')
            time_val  = log.get('time', '---')
            name      = log.get('name', '---')

            if direction == 'In':
                session = {
                    'plate':      plate,
                    'name':       name,
                    'entry_time': time_val,
                    'exit_time':  '---',
                    'status':     'Đang gửi'
                }
                sessions_map[plate] = session
                sessions_order.append(session)
            elif direction == 'Out' and plate in sessions_map:
                sessions_map[plate]['exit_time'] = time_val
                sessions_map[plate]['status']    = 'Đã ra'

        result = list(reversed(sessions_order))
        for i, row in enumerate(result, 1):
            row['stt'] = i

        return jsonify(result)
    except Exception as e:
        print(f"History error: {e}")
        return jsonify([])


# ── Member registration ────────────────────────────────────────────────────
@api_bp.route('/register', methods=['POST'])
def register():
    data = request.json
    name = data.get('name')
    if name:
        MemberModel.add_member(name, data.get('phone'), data.get('plate'))
        return jsonify({"status": "success"})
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
