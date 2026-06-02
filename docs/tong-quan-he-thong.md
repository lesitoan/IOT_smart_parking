# Tổng quan hệ thống Smart Parking

## Mục tiêu

Project xây dựng hệ thống bãi đỗ xe thông minh có các khả năng:

- Quản lý xe đã đăng ký theo biển số, tên chủ xe, tên xe và thời hạn đăng ký.
- Nhận diện biển số từ camera để tự động cho xe vào/ra.
- Điều khiển barie bằng lệnh từ web hoặc từ kết quả nhận diện biển số.
- Theo dõi trạng thái 4 ô đỗ xe theo thời gian thực.
- Lưu lịch sử phiên gửi xe: thời gian vào, thời gian ra, trạng thái.
- Cảnh báo khi có tín hiệu cháy/khói, mở barie và phát âm thanh cảnh báo.

## Kiến trúc tổng thể

```mermaid
flowchart LR
    CAM["ESP32-CAM\nStream HTTP"] --> OCR["Nhận diện biển số\nYOLO + PaddleOCR"]
    OCR --> API["Flask Backend\n/api/plate/check"]
    WEB["Web Dashboard"] --> API
    API --> FB["Firebase Realtime Database"]
    API --> MQTT["MQTT Broker\nbroker.hivemq.com"]
    MQTT --> ESP["ESP32 Smart Parking"]
    ESP --> MQTT
    ESP --> HW["Servo, IR sensors,\nLCD, buzzer, fire sensor"]
    MQTT --> API
    API --> WEB
```

## Các thành phần chính

### 1. Web dashboard

File chính: `Smart_Parking_ESP/app/templates/index.html`

Chức năng:

- Đăng nhập admin.
- Xem camera stream có overlay nhận diện biển số.
- Xem trạng thái MQTT online/offline.
- Xem trạng thái 4 ô đỗ.
- Mở/đóng barie thủ công.
- Đăng ký xe thành viên.
- Xem danh sách xe đã đăng ký.
- Xem lịch sử vào/ra toàn bộ hoặc theo từng xe.
- Hiện popup kết quả quét biển số.
- Hiện modal cảnh báo cháy và phát âm thanh.

### 2. Flask backend

Entry point: `Smart_Parking_ESP/run.py`

Khi app khởi động, `create_app()` trong `Smart_Parking_ESP/app/__init__.py` sẽ:

- Tạo Flask app.
- Khởi tạo Firebase bằng `init_firebase()`.
- Khởi tạo MQTT client bằng `init_mqtt()`.
- Đăng ký web routes và API routes.

Backend là nơi điều phối:

- Nhận request từ dashboard.
- Đọc/ghi Firebase.
- Publish lệnh mở/đóng barie qua MQTT.
- Nhận trạng thái gate, slots, fire từ MQTT.
- Xử lý logic xe vào/ra dựa trên biển số.

### 3. Firebase Realtime Database

Firebase được dùng làm database chính. Các model trong `Smart_Parking_ESP/app/models` thao tác với Firebase:

- `AdminModel`: xác thực admin.
- `MemberModel`: quản lý xe đã đăng ký.
- `LogModel`: quản lý phiên gửi xe, xe đang trong bãi và lịch sử.

Dữ liệu mẫu nằm trong `db.json`.

### 4. MQTT

File chính: `Smart_Parking_ESP/app/core/mqtt_client.py`

MQTT giúp backend giao tiếp với ESP32:

- Backend publish lệnh `open` hoặc `close` cho barie.
- ESP32 publish trạng thái barie.
- ESP32 publish trạng thái 4 ô đỗ.
- ESP32 publish trạng thái cháy/khói.

Broker đang dùng: `broker.hivemq.com:1883`.

### 5. Nhận diện biển số

Có 2 cách đang tồn tại trong project:

- Stream trực tiếp trên web: `Smart_Parking_ESP/app/services/license_stream.py`
  - Flask đọc stream từ ESP32-CAM.
  - Dùng YOLO model `detect_license/best.pt` để phát hiện vùng biển số.
  - Dùng PaddleOCR để đọc ký tự.
  - Gọi trực tiếp `process_plate_event()` để xử lý xe vào/ra.

- Script độc lập: `detect_license/index.py`
  - Đọc stream từ ESP32-CAM.
  - Dùng YOLO + PaddleOCR.
  - Gửi biển số về backend qua `POST /api/plate/check`.

### 6. ESP32 Smart Parking

File: `Smart_Parking_ESP/arduino/smart_parking/smart_parking.ino`

Chức năng:

- Đọc 4 cảm biến IR cho 4 ô đỗ.
- Đọc cảm biến IR cổng.
- Đọc cảm biến lửa/khói.
- Điều khiển servo barie.
- Hiển thị LCD I2C.
- Điều khiển buzzer.
- Kết nối WiFi và MQTT.
- Subscribe topic lệnh barie.
- Publish trạng thái slots, gate và fire.

### 7. ESP32-CAM

File: `Smart_Parking_ESP/arduino/smart_parking/esp_cam/esp_cam.ino`

Chức năng:

- Kết nối WiFi.
- Khởi tạo camera AI-Thinker.
- Tạo HTTP MJPEG stream tại `http://<ip-esp32-cam>/`.
- Backend hoặc script OCR đọc stream này để nhận diện biển số.

## Cấu trúc source code

```text
DoAnCuoiKy_final/
├── Smart_Parking_ESP/
│   ├── run.py
│   ├── config.py
│   ├── camera_ocr.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── controllers/
│   │   │   ├── api.py
│   │   │   └── web.py
│   │   ├── core/
│   │   │   ├── firebase.py
│   │   │   └── mqtt_client.py
│   │   ├── models/
│   │   │   ├── admin.py
│   │   │   ├── log.py
│   │   │   └── member.py
│   │   ├── services/
│   │   │   ├── entry_exit_service.py
│   │   │   └── license_stream.py
│   │   ├── static/
│   │   └── templates/
│   └── arduino/
│       └── smart_parking/
│           ├── smart_parking.ino
│           └── esp_cam/
│               └── esp_cam.ino
├── detect_license/
│   ├── index.py
│   ├── best.pt
│   └── requirements.txt
├── db.json
└── docs/
```

## Nguyên tắc hoạt động cốt lõi

- Dashboard không điều khiển phần cứng trực tiếp. Dashboard gọi Flask API.
- Flask backend không điều khiển servo trực tiếp. Backend gửi lệnh qua MQTT.
- ESP32 là thiết bị thực thi lệnh vật lý và gửi trạng thái cảm biến về server.
- Firebase là nơi lưu dữ liệu quản trị và lịch sử.
- Luồng xe vào/ra được quyết định bằng trạng thái `current_parking`: nếu biển số đã có trong `current_parking` thì lần quét tiếp theo là xe ra, nếu chưa có thì là xe vào.
