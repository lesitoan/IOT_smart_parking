from firebase_admin import db
from datetime import datetime

class LogModel:
    @staticmethod
    def get_all():
        ref = db.reference('logs')
        data = ref.get() or {}
        # Convert dictionary to list of logs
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
