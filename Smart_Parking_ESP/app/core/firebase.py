import firebase_admin
from firebase_admin import credentials, db
from config import Config

def init_firebase():
    if not firebase_admin._apps:
        try:
            cred = credentials.Certificate(Config.FIREBASE_SERVICE_ACCOUNT_KEY)
            firebase_admin.initialize_app(cred, {
                'databaseURL': Config.FIREBASE_DATABASE_URL
            })
            print("✅ Kết nối Firebase thành công!")
        except Exception as e:
            print(f"❌ Lỗi: Không tìm thấy file key hoặc sai link. Chi tiết: {e}")
