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
AUTO_CLOSE_DELAY_SECONDS = 10
GATE_RETRY_ATTEMPTS = 6
GATE_RETRY_DELAY_SECONDS = 2

# Arduino gate commands are currently reversed:
# "close" opens the barrier, "open" closes it.
GATE_OPEN_ACTION = "close"
GATE_CLOSE_ACTION = "open"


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


def _schedule_gate_close():
    def close_gate_with_retry():
        try:
            _publish_gate_with_retry(GATE_CLOSE_ACTION, "auto close")
        except Exception as e:
            print(f"Gate auto close error: {e}")

    timer = threading.Timer(AUTO_CLOSE_DELAY_SECONDS, close_gate_with_retry)
    timer.daemon = True
    timer.start()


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
            gate_opened = _publish_gate_with_retry(
                GATE_OPEN_ACTION,
                f"open gate for plate {plate}",
                on_success=_schedule_gate_close
            )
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
