import re
import threading
import time
from datetime import datetime

from app.models.log import LogModel

_plate_whitelist = re.compile(r"[A-Z0-9]")
_lock = threading.Lock()
_recent_events: dict[str, float] = {}
_recent_actions: dict[str, float] = {}

MIN_OUT_SECONDS = 10
ACTION_COOLDOWN_SECONDS = 5
EVENT_CACHE_SECONDS = 120
DEFAULT_NAME = "Guest"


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
    logs = LogModel.get_all()
    if not logs:
        return None

    sorted_logs = sorted(logs, key=lambda row: row.get("time", ""))
    open_entry = None
    for row in sorted_logs:
        if _normalize_plate(row.get("plate", "")) != plate:
            continue
        direction = str(row.get("direction", "")).strip().lower()
        if direction == "in":
            open_entry = row
        elif direction == "out":
            open_entry = None
    return open_entry


def process_plate_event(payload: dict) -> dict:
    now = time.time()
    event_id = str(payload.get("event_id", "")).strip()
    plate = _normalize_plate(payload.get("plate", ""))

    if not plate:
        return {"ok": False, "reason": "invalid_plate"}

    with _lock:
        _cleanup_cache(now)

        if event_id and event_id in _recent_events:
            return {"ok": False, "reason": "duplicate_event"}

        last_action_key = f"{plate}"
        last_action_time = _recent_actions.get(last_action_key, 0.0)
        if now - last_action_time < ACTION_COOLDOWN_SECONDS:
            return {"ok": False, "reason": "cooldown"}

        open_entry = _find_latest_open_entry(plate)
        action = "In"
        if open_entry:
            entry_dt = _parse_time(open_entry.get("time"))
            enough_stay = True
            if entry_dt:
                enough_stay = (datetime.now() - entry_dt).total_seconds() >= MIN_OUT_SECONDS
            if enough_stay:
                action = "Out"

        LogModel.add_log(DEFAULT_NAME, plate, direction=action)

        if event_id:
            _recent_events[event_id] = now
        _recent_actions[last_action_key] = now

    return {"ok": True, "plate": plate, "direction": action}
