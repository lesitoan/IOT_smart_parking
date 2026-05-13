from datetime import datetime

from firebase_admin import db


class LogModel:
    @staticmethod
    def get_all():
        ref = db.reference('logs')
        data = ref.get() or {}
        all_logs = [{"id": k, **v} for k, v in data.items() if isinstance(v, dict)]
        return all_logs

    @staticmethod
    def add_log(name, plate, direction="In"):
        ref = db.reference('logs')
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ref.push({
            "time": now,
            "name": name,
            "plate": plate,
            "direction": direction
        })

    @staticmethod
    def get_current_parking(plate=None):
        ref = db.reference('current_parking')
        if plate:
            data = ref.child(plate).get()
            return data if isinstance(data, dict) else None
        data = ref.get() or {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def find_current_by_plate(plate):
        return LogModel.get_current_parking(plate)

    @staticmethod
    def start_parking_session(vehicle):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        session = {
            "plate": vehicle["plate"],
            "owner_name": vehicle.get("owner_name", "---"),
            "vehicle_name": vehicle.get("vehicle_name", "---"),
            "entry_time": now,
            "exit_time": "",
            "status": "In"
        }
        session_ref = db.reference('parking_sessions').push(session)
        session_id = session_ref.key
        db.reference('current_parking').child(vehicle["plate"]).set({
            "plate": vehicle["plate"],
            "owner_name": vehicle.get("owner_name", "---"),
            "vehicle_name": vehicle.get("vehicle_name", "---"),
            "session_id": session_id,
            "entry_time": now,
            "status": "in"
        })
        return {"id": session_id, **session}

    @staticmethod
    def finish_parking_session(plate):
        current = LogModel.find_current_by_plate(plate)
        if not current:
            return None

        session_id = current.get("session_id")
        exit_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if session_id:
            db.reference('parking_sessions').child(session_id).update({
                "exit_time": exit_time,
                "status": "Out"
            })

        db.reference('current_parking').child(plate).delete()
        return {
            "session_id": session_id,
            "plate": plate,
            "entry_time": current.get("entry_time", ""),
            "exit_time": exit_time,
            "owner_name": current.get("owner_name", "---"),
            "vehicle_name": current.get("vehicle_name", "---"),
            "status": "Out"
        }

    @staticmethod
    def get_parking_sessions(plate=None):
        ref = db.reference('parking_sessions')
        data = ref.get() or {}
        sessions = []
        for key, value in data.items():
            if not isinstance(value, dict):
                continue
            row = {"id": key, **value}
            if plate and row.get("plate") != plate:
                continue
            sessions.append(row)
        return sorted(sessions, key=lambda item: item.get("entry_time", ""), reverse=True)

    @staticmethod
    def get_vehicle_status_map():
        data = LogModel.get_current_parking() or {}
        return {plate: "in" for plate in data.keys()}

    @staticmethod
    def build_history_rows(plate=None):
        sessions = LogModel.get_parking_sessions(plate)
        rows = []
        for index, session in enumerate(sessions, 1):
            rows.append({
                "stt": index,
                "plate": session.get("plate", "---"),
                "name": session.get("owner_name", "---"),
                "vehicle_name": session.get("vehicle_name", "---"),
                "entry_time": session.get("entry_time", "---"),
                "exit_time": session.get("exit_time") or "---",
                "status": "Đang đỗ" if session.get("status") == "In" else "Đã ra"
            })
        return rows

    @staticmethod
    def get_vehicle_history(plate):
        return LogModel.build_history_rows(plate)

    @staticmethod
    def get_latest_open_entry(plate):
        sessions = LogModel.get_parking_sessions(plate)
        for session in sessions:
            if session.get("status") == "In":
                return session
        return None
