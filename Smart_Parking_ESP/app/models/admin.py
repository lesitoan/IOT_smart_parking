from firebase_admin import db

class AdminModel:
    @staticmethod
    def authenticate(username, password):
        ref = db.reference('admins')
        admins = ref.get() or {}
        
        if username in admins:
            db_password = admins[username].get('password')
            if str(db_password) == str(password):
                return True
        return False
