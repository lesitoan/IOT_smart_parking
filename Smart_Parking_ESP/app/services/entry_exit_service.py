import re
import threading
import time
from datetime import datetime

from app.models.log import LogModel
from app.models.member import MemberModel

_plate_whitelist = re.compile(r"[A-Z0-9]")
_lock = threading.Lock()
_notification_lock = threading.Lock()
_recent_events: dict[str, float] = {}
_recent_actions: dict[str, float] = {}
_recent_notifications: dict[str, float] = {}
_scan_notifications: list[dict] = []
_notification_seq = 0

ACTION_COOLDOWN_SECONDS = 60
EVENT_CACHE_SECONDS = 60
AUTO_CLOSE_DELAY_SECONDS = 10
NOTIFICATION_CACHE_SECONDS = 300
NOTIFICATION_DEDUPE_SECONDS = 4
GATE_RETRY_ATTEMPTS = 6
GATE_RETRY_DELAY_SECONDS = 2

GATE_OPEN_ACTION = "open"
GATE_CLOSE_ACTION = "close"


def _normalize_plate(plate: str) -> str:
    if not plate:
        return ""
    return "".join(_plate_whitelist.findall(str(plate).upper()))


def _parse_time(time_str: str) -> datetime | None:
    if not time_str:
        return None
    try:
        return datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return None


def _cleanup_cache(now: float):
    stale_event_keys = [k for k, ts in _recent_events.items() if now - ts > EVENT_CACHE_SECONDS]
    for key in stale_event_keys:
        _recent_events.pop(key, None)

    stale_action_keys = [k for k, ts in _recent_actions.items() if now - ts > EVENT_CACHE_SECONDS]
    for key in stale_action_keys:
        _recent_actions.pop(key, None)


def _find_latest_open_entry(plate: str) -> dict | None:
    return LogModel.get_latest_open_entry(_normalize_plate(plate))


def _has_empty_parking_slot() -> bool:
    try:
        from app.core.mqtt_client import get_slots
        slots = get_slots()
    except Exception:
        slots = {}

    if not slots:
        try:
            from firebase_admin import db
            slots = db.reference('slots').get() or {}
        except Exception:
            slots = {}

    if isinstance(slots, dict) and slots:
        for value in slots.values():
            if isinstance(value, dict):
                status = str(value.get("status", "")).lower()
                if status in ("empty", "free", "available"):
                    return True
            elif str(value).lower() in ("empty", "free", "available", "true", "1"):
                return True
        return False

    current_parking = LogModel.get_current_parking() or {}
    return len(current_parking) < 4


def _push_scan_notification(kind: str, title: str, message: str, plate: str = "", direction: str = "", dedupe_key: str = ""):
    global _notification_seq

    now = time.time()
    normalized_plate = _normalize_plate(plate)
    key = dedupe_key or f"{kind}:{normalized_plate}:{direction}"

    with _notification_lock:
        stale_notification_keys = [
            k for k, ts in _recent_notifications.items()
            if now - ts > NOTIFICATION_DEDUPE_SECONDS
        ]
        for stale_key in stale_notification_keys:
            _recent_notifications.pop(stale_key, None)

        last_notification_time = _recent_notifications.get(key, 0.0)
        if now - last_notification_time < NOTIFICATION_DEDUPE_SECONDS:
            return

        _notification_seq += 1
        _recent_notifications[key] = now
        _scan_notifications.append({
            "id": _notification_seq,
            "kind": kind,
            "title": title,
            "message": message,
            "plate": normalized_plate,
            "direction": direction,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "created_ts": now
        })

        _scan_notifications[:] = [
            item for item in _scan_notifications
            if now - item.get("created_ts", now) <= NOTIFICATION_CACHE_SECONDS
        ][-30:]


def get_scan_notifications(after_id: int = 0):
    now = time.time()
    with _notification_lock:
        _scan_notifications[:] = [
            item for item in _scan_notifications
            if now - item.get("created_ts", now) <= NOTIFICATION_CACHE_SECONDS
        ]
        return [
            {k: v for k, v in item.items() if k != "created_ts"}
            for item in _scan_notifications
            if item.get("id", 0) > after_id
        ]


def _publish_gate_with_retry(action: str, label: str, attempt: int = 1, on_success=None) -> bool:
    try:
        from app.core.mqtt_client import publish_gate
        ok = publish_gate(action)
    except Exception as e:
        ok = False
        print(f"[GATE] {label} publish error: {e}")

    if ok:
        print(f"[GATE] {label} -> OK")
        if on_success:
            on_success()
        return True

    if attempt >= GATE_RETRY_ATTEMPTS:
        print(f"[GATE] {label} -> FAIL after {attempt} attempts")
        return False

    print(f"[GATE] {label} -> retry {attempt + 1}/{GATE_RETRY_ATTEMPTS} in {GATE_RETRY_DELAY_SECONDS}s")

    timer = threading.Timer(
        GATE_RETRY_DELAY_SECONDS,
        lambda: _publish_gate_with_retry(action, label, attempt + 1, on_success)
    )
    timer.daemon = True
    timer.start()
    return False


def schedule_gate_close():
    def close_gate_with_retry():
        try:
            _publish_gate_with_retry(GATE_CLOSE_ACTION, "auto close")
        except Exception as e:
            print(f"Gate auto close error: {e}")

    print(f"[GATE] auto close scheduled in {AUTO_CLOSE_DELAY_SECONDS}s")
    timer = threading.Timer(AUTO_CLOSE_DELAY_SECONDS, close_gate_with_retry)
    timer.daemon = True
    timer.start()


def process_plate_event(payload: dict) -> dict:
    now = time.time()
    event_id = str(payload.get("event_id", "")).strip()
    plate = _normalize_plate(payload.get("plate", ""))
    confidence = payload.get("confidence")

    if not plate:
        _push_scan_notification(
            "error",
            "Lỗi quét biển số",
            "Không nhận diện được biển số hợp lệ.",
            dedupe_key="error:invalid_plate"
        )
        return {"ok": False, "reason": "invalid_plate", "gate_opened": False}

    with _lock:
        _cleanup_cache(now)

        if event_id and event_id in _recent_events:
            _push_scan_notification(
                "warning",
                "Quét trùng biển số",
                f"Biển số {plate} vừa được xử lý, hệ thống đã bỏ qua lần quét này.",
                plate,
                dedupe_key=f"warning:duplicate:{plate}"
            )
            return {"ok": False, "plate": plate, "reason": "duplicate_event", "gate_opened": False}

        last_action_time = _recent_actions.get(plate, 0.0)
        if now - last_action_time < ACTION_COOLDOWN_SECONDS:
            _push_scan_notification(
                "warning",
                "Quét quá nhiều lần",
                f"Biển số {plate} vừa được xử lý. Vui lòng chờ thêm trước khi quét lại.",
                plate,
                dedupe_key=f"warning:cooldown:{plate}"
            )
            return {"ok": False, "plate": plate, "reason": "cooldown", "gate_opened": False}

        vehicle = MemberModel.get_vehicle_by_plate(plate)
        if not vehicle:
            if event_id:
                _recent_events[event_id] = now
            _push_scan_notification(
                "error",
                "Xe chưa đăng ký",
                f"Biển số {plate} chưa có trong danh sách xe đã đăng ký.",
                plate,
                dedupe_key=f"error:not_registered:{plate}"
            )
            return {
                "ok": False,
                "plate": plate,
                "registered": False,
                "reason": "not_registered",
                "gate_opened": False
            }

        if MemberModel.is_vehicle_expired(vehicle):
            if event_id:
                _recent_events[event_id] = now
            _push_scan_notification(
                "error",
                "Xe đã hết hạn đăng ký",
                f"Biển số {plate} đã hết hạn đăng ký ngày {vehicle.get('expires_at', '---')}.",
                plate,
                dedupe_key=f"error:expired:{plate}"
            )
            return {
                "ok": False,
                "plate": plate,
                "registered": True,
                "reason": "expired",
                "expires_at": vehicle.get("expires_at", ""),
                "gate_opened": False
            }

        current = LogModel.find_current_by_plate(plate)
        if current:
            session = LogModel.finish_parking_session(plate)
            direction = "Out"
        else:
            if not _has_empty_parking_slot():
                if event_id:
                    _recent_events[event_id] = now
                _push_scan_notification(
                    "error",
                    "Bãi xe đã hết chỗ",
                    f"Không còn ô trống cho biển số {plate}.",
                    plate,
                    dedupe_key=f"error:parking_full:{plate}"
                )
                return {
                    "ok": False,
                    "plate": plate,
                    "registered": True,
                    "reason": "parking_full",
                    "gate_opened": False
                }
            session = LogModel.start_parking_session(vehicle)
            direction = "In"

        gate_opened = False
        try:
            gate_opened = _publish_gate_with_retry(
                GATE_OPEN_ACTION,
                f"open gate for plate {plate}",
                on_success=schedule_gate_close
            )
        except Exception as e:
            print(f"Gate publish error: {e}")

        if event_id:
            _recent_events[event_id] = now
        _recent_actions[plate] = now

    if direction == "In":
        _push_scan_notification(
            "success",
            "Xe vào thành công",
            f"Biển số {plate} đã vào bãi.",
            plate,
            direction,
            dedupe_key=f"success:in:{plate}"
        )
    else:
        _push_scan_notification(
            "success",
            "Xe ra thành công",
            f"Biển số {plate} đã rời bãi.",
            plate,
            direction,
            dedupe_key=f"success:out:{plate}"
        )

    return {
        "ok": True,
        "plate": plate,
        "registered": True,
        "direction": direction,
        "gate_opened": gate_opened,
        "vehicle": vehicle,
        "session": session,
        "confidence": confidence
    }
