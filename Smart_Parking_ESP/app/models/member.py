from firebase_admin import db

class MemberModel:
    @staticmethod
    def get_all():
        ref = db.reference('members')
        return ref.get() or {}

    @staticmethod
    def add_member(name, phone, plate):
        ref = db.reference('members')
        ref.child(name).set({
            "phone": phone,
            "plate": plate
        })
