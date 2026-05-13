import re
import threading
import time
from datetime import datetime

from app.models.log import LogModel
from app.models.member import MemberModel

_plate_whitelist = re.compile(r"[A-Z0-9]")
_lock = threading.Lock()
_recent_events: dict[str, float] = {}
_recent_actions: dict[str, float] = {}

ACTION_COOLDOWN_SECONDS = 60
EVENT_CACHE_SECONDS = 60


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


def process_plate_event(payload: dict) -> dict:
    now = time.time()
    event_id = str(payload.get("event_id", "")).strip()
    plate = _normalize_plate(payload.get("plate", ""))
    confidence = payload.get("confidence")

    if not plate:
        return {"ok": False, "reason": "invalid_plate", "gate_opened": False}

    with _lock:
        _cleanup_cache(now)

        if event_id and event_id in _recent_events:
            return {"ok": False, "plate": plate, "reason": "duplicate_event", "gate_opened": False}

        last_action_time = _recent_actions.get(plate, 0.0)
        if now - last_action_time < ACTION_COOLDOWN_SECONDS:
            return {"ok": False, "plate": plate, "reason": "cooldown", "gate_opened": False}

        vehicle = MemberModel.get_vehicle_by_plate(plate)
        if not vehicle:
            if event_id:
                _recent_events[event_id] = now
            return {
                "ok": False,
                "plate": plate,
                "registered": False,
                "reason": "not_registered",
                "gate_opened": False
            }

        current = LogModel.find_current_by_plate(plate)
        if current:
            session = LogModel.finish_parking_session(plate)
            direction = "Out"
        else:
            session = LogModel.start_parking_session(vehicle)
            direction = "In"

        gate_opened = False
        try:
            from app.core.mqtt_client import publish_gate
            gate_opened = publish_gate("open")
        except Exception as e:
            print(f"Gate publish error: {e}")

        if event_id:
            _recent_events[event_id] = now
        _recent_actions[plate] = now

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
