import cv2
import easyocr
import time
from datetime import datetime
from config import Config
from app.core.firebase import init_firebase
from app.models.member import MemberModel
from app.models.log import LogModel

# Initialize Firebase using shared core function
init_firebase()

reader = easyocr.Reader(['en']) 

def process_and_save(plate_text):
    """Kiểm tra biển số và lưu lịch sử"""
    plate_text = plate_text.replace(" ", "").replace(".", "").upper()
    
    # Lấy danh sách thành viên từ Firebase Model
    members = MemberModel.get_all()
    name = "Guest" # Mặc định là vãng lai
    
    if members:
        for m_name, info in members.items():
            # So sánh biển số quét được với biển trong DB
            db_plate = str(info.get('plate', '')).replace(" ", "").replace(".", "").upper()
            if plate_text == db_plate:
                name = m_name
                break

    # Đẩy lên Firebase logs thông qua Model
    LogModel.add_log(name, plate_text, direction="In")
    print(f"✅ Đã lưu Firebase: {name} - {plate_text}")

# --- 3. VÒNG LẶP XỬ LÝ CHÍNH ---
def main():
    print("🚀 Hệ thống AI đang khởi động...")
    cap = cv2.VideoCapture(Config.OCR_STREAM_URL)
    
    last_scan_time = 0
    
    while True:
        ret, frame = cap.read()
        if not ret:
            print("❌ Không kết nối được Camera!")
            break

        # Hiển thị khung hình để theo dõi
        cv2.putText(frame, "DANG QUET BIEN SO...", (20, 40), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.imshow("DUT - AI Camera", frame)

        # Quét mỗi OCR_SCAN_INTERVAL giây
        if time.time() - last_scan_time > Config.OCR_SCAN_INTERVAL:
            # AI đọc chữ trong ảnh
            results = reader.readtext(frame)
            
            for (bbox, text, prob) in results:
                # Chỉ lấy nếu độ tin cậy > OCR_MIN_CONFIDENCE
                if len(text) > 4 and prob > Config.OCR_MIN_CONFIDENCE:
                    print(f"🔍 Phát hiện biển số: {text} ({round(prob*100)}%)")
                    process_and_save(text)
                    last_scan_time = time.time()
                    break # Quét được 1 biển là dừng lượt này

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
