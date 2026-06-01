import re
from datetime import datetime
from calendar import monthrange

from firebase_admin import db

_plate_whitelist = re.compile(r"[A-Z0-9]")


class MemberModel:
    @staticmethod
    def normalize_plate(plate):
        if not plate:
            return ""
        return "".join(_plate_whitelist.findall(str(plate).upper()))

    @staticmethod
    def get_all():
        ref = db.reference('members')
        return ref.get() or {}

    @staticmethod
    def add_member(name, phone, plate):
        normalized_plate = MemberModel.normalize_plate(plate)
        ref = db.reference('members')
        ref.child(name).set({
            "phone": phone,
            "plate": normalized_plate
        })

    @staticmethod
    def get_registered_vehicles():
        ref = db.reference('registered_vehicles')
        data = ref.get() or {}
        vehicles = []
        for key, value in data.items():
            if not isinstance(value, dict):
                continue
            vehicle = {"id": key, **value}
            vehicle["plate"] = MemberModel.normalize_plate(vehicle.get("plate") or key)
            vehicles.append(vehicle)
        return sorted(vehicles, key=lambda item: item.get("created_at", ""), reverse=True)

    @staticmethod
    def get_vehicle_by_plate(plate):
        normalized_plate = MemberModel.normalize_plate(plate)
        if not normalized_plate:
            return None
        data = db.reference('registered_vehicles').child(normalized_plate).get()
        if not isinstance(data, dict):
            return None
        return {"id": normalized_plate, "plate": normalized_plate, **data}

    @staticmethod
    def add_months(base_date, months):
        month_index = base_date.month - 1 + months
        year = base_date.year + month_index // 12
        month = month_index % 12 + 1
        day = min(base_date.day, monthrange(year, month)[1])
        return base_date.replace(year=year, month=month, day=day)

    @staticmethod
    def is_vehicle_expired(vehicle):
        expires_at = vehicle.get("expires_at") if isinstance(vehicle, dict) else ""
        if not expires_at:
            return False
        try:
            return datetime.now().date() > datetime.strptime(expires_at, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return False

    @staticmethod
    def add_registered_vehicle(plate, owner_name, vehicle_name, duration_months=1):
        normalized_plate = MemberModel.normalize_plate(plate)
        if not normalized_plate:
            raise ValueError("plate is required")

        try:
            duration_months = int(duration_months)
        except (TypeError, ValueError):
            duration_months = 1
        if duration_months not in (1, 2, 3, 6, 12):
            raise ValueError("duration_months must be one of 1, 2, 3, 6, 12")

        now_dt = datetime.now()
        expires_at = MemberModel.add_months(now_dt, duration_months).strftime("%Y-%m-%d")
        now = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        vehicle = {
            "plate": normalized_plate,
            "owner_name": str(owner_name).strip(),
            "vehicle_name": str(vehicle_name).strip(),
            "duration_months": duration_months,
            "expires_at": expires_at,
            "status": "active",
            "created_at": now
        }
        db.reference('registered_vehicles').child(normalized_plate).set(vehicle)
        db.reference('members').child(vehicle["owner_name"]).set({
            "phone": "",
            "plate": normalized_plate,
            "vehicle_name": vehicle["vehicle_name"],
            "duration_months": duration_months,
            "expires_at": expires_at
        })
        return {"id": normalized_plate, **vehicle}

    @staticmethod
    def delete_registered_vehicle(plate):
        normalized_plate = MemberModel.normalize_plate(plate)
        if not normalized_plate:
            raise ValueError("plate is required")

        vehicle = MemberModel.get_vehicle_by_plate(normalized_plate)
        if not vehicle:
            return False

        db.reference('registered_vehicles').child(normalized_plate).delete()

        members_ref = db.reference('members')
        members = members_ref.get() or {}
        for key, value in members.items():
            if isinstance(value, dict) and MemberModel.normalize_plate(value.get("plate")) == normalized_plate:
                members_ref.child(key).delete()

        return True
