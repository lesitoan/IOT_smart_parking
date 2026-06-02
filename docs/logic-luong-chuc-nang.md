# Logic luồng chức năng

Tài liệu này mô tả các luồng nghiệp vụ chính của hệ thống Smart Parking.

## 1. Luồng khởi động hệ thống

```mermaid
sequenceDiagram
    participant User as Người vận hành
    participant Flask as Flask Backend
    participant Firebase as Firebase
    participant MQTT as MQTT Broker
    participant ESP as ESP32

    User->>Flask: Chạy python run.py
    Flask->>Firebase: init_firebase()
    Flask->>MQTT: init_mqtt()
    Flask->>Flask: Đăng ký web_bp và api_bp
    ESP->>MQTT: Kết nối broker
    ESP->>MQTT: Subscribe smart_parking/gate/cmd
    ESP->>MQTT: Publish gate/status, slots, fire/status
    MQTT->>Flask: Đẩy trạng thái về backend
```

Kết quả:

- Web dashboard sẵn sàng tại `http://<server-ip>:5000/`.
- Backend có thể đọc/ghi Firebase.
- Backend nhận được trạng thái phần cứng qua MQTT nếu ESP32 đang online.

## 2. Luồng đăng nhập admin

```mermaid
sequenceDiagram
    participant Web as Dashboard
    participant API as Flask API
    participant Firebase as Firebase

    Web->>API: POST /api/login
    API->>Firebase: Đọc admins/{username}
    Firebase-->>API: Thông tin admin
    API-->>Web: success hoặc 401 error
    Web->>Web: Lưu isLoggedIn vào localStorage nếu thành công
```

Logic:

- Web gửi `username`, `password`.
- `AdminModel.authenticate()` đọc nhánh `admins`.
- Nếu password trùng khớp thì trả về `{"status": "success"}`.
- Web hiện dashboard và bắt đầu polling dữ liệu mỗi 3 giây.

## 3. Luồng đăng ký xe thành viên

```mermaid
sequenceDiagram
    participant Web as Dashboard
    participant API as Flask API
    participant Firebase as Firebase

    Web->>API: POST /api/vehicles/register
    API->>API: Chuẩn hóa biển số
    API->>API: Kiểm tra owner_name, vehicle_name, duration_months
    API->>Firebase: Ghi registered_vehicles/{plate}
    API->>Firebase: Ghi members/{owner_name}
    API-->>Web: Trả về vehicle vừa tạo
    Web->>API: GET /api/vehicles
    API-->>Web: Danh sách xe mới nhất
```

Input bắt buộc:

- `plate`
- `owner_name`
- `vehicle_name`

Thời hạn hợp lệ:

- 1, 2, 3, 6 hoặc 12 tháng.

Dữ liệu ghi vào Firebase:

- `registered_vehicles/{plate}`: dữ liệu chính của xe.
- `members/{owner_name}`: dữ liệu tương thích với logic cũ.

## 4. Luồng nhận diện biển số từ camera trên web

```mermaid
flowchart TD
    A["Web hiển thị img /camera/detect-stream"] --> B["Flask generate_license_frames()"]
    B --> C["Đọc stream từ ESP32-CAM"]
    C --> D["YOLO phát hiện vùng biển số"]
    D --> E["PaddleOCR đọc ký tự"]
    E --> F{"Biển số hợp lệ và đủ tin cậy?"}
    F -- Không --> G["Tiếp tục stream frame"]
    F -- Có --> H["Gọi process_plate_event()"]
    H --> I["Xử lý xe vào/ra, Firebase, MQTT"]
    I --> J["Trả frame có bounding box về dashboard"]
```

Điều kiện nhận diện trong `license_stream.py`:

- Vùng biển số có confidence >= `LICENSE_CONF_THRES`, mặc định 0.7.
- OCR có confidence trung bình >= `LICENSE_OCR_THRES`, mặc định 0.80.
- Biển số có độ dài tối thiểu 5 ký tự.
- Biển số phải được thấy lặp lại tối thiểu `LICENSE_MIN_HITS`, mặc định 2 lần.
- Có cooldown giữa các lần submit.

## 5. Luồng nhận diện biển số bằng script độc lập

```mermaid
sequenceDiagram
    participant Script as detect_license/index.py
    participant Camera as ESP32-CAM
    participant API as Flask API
    participant Service as entry_exit_service

    Script->>Camera: Đọc stream HTTP
    Script->>Script: YOLO detect + PaddleOCR
    Script->>API: POST /api/plate/check
    API->>Service: process_plate_event(payload)
    Service-->>API: Kết quả xử lý
    API-->>Script: JSON result
```

Script này phù hợp khi muốn chạy nhận diện riêng ngoài web dashboard.

## 6. Logic xử lý xe vào/ra

Hàm chính: `process_plate_event(payload)` trong `entry_exit_service.py`.

```mermaid
flowchart TD
    A["Nhận payload biển số"] --> B["Chuẩn hóa biển số"]
    B --> C{"Biển số rỗng/không hợp lệ?"}
    C -- Có --> C1["Thông báo invalid_plate, không mở cổng"]
    C -- Không --> D{"Trùng event_id?"}
    D -- Có --> D1["Bỏ qua duplicate_event"]
    D -- Không --> E{"Đang trong cooldown 60s?"}
    E -- Có --> E1["Bỏ qua cooldown"]
    E -- Không --> F["Tìm xe trong registered_vehicles"]
    F --> G{"Xe đã đăng ký?"}
    G -- Không --> G1["Thông báo not_registered, không mở cổng"]
    G -- Có --> H{"Xe hết hạn?"}
    H -- Có --> H1["Thông báo expired, không mở cổng"]
    H -- Không --> I{"Xe đang trong current_parking?"}
    I -- Có --> J["Kết thúc phiên gửi xe: xe ra"]
    I -- Không --> K{"Còn ô trống?"}
    K -- Không --> K1["Thông báo parking_full, không mở cổng"]
    K -- Có --> L["Tạo phiên gửi xe: xe vào"]
    J --> M["Publish MQTT open gate"]
    L --> M
    M --> N["Lên lịch đóng cổng sau 10s"]
    N --> O["Push notification thành công"]
```

Quy tắc quan trọng:

- Biển số được chuẩn hóa, chỉ giữ chữ cái A-Z và số 0-9.
- Nếu biển số đã có trong `current_parking` thì lần quét được xem là xe ra.
- Nếu biển số chưa có trong `current_parking` thì lần quét được xem là xe vào.
- Xe vào cần thỏa:
  - Đã đăng ký.
  - Chưa hết hạn.
  - Bãi còn ô trống.
- Sau khi chấp nhận vào/ra, backend publish lệnh `open` qua MQTT.
- Nếu publish mở cổng thành công, backend lên lịch gửi lệnh `close` sau 10 giây.

## 7. Luồng điều khiển barie thủ công

```mermaid
sequenceDiagram
    participant Web as Dashboard
    participant API as Flask API
    participant MQTT as MQTT Broker
    participant ESP as ESP32
    participant Servo as Servo Barie

    Web->>API: POST /api/gate/open hoặc /api/gate/close
    API->>MQTT: Publish smart_parking/gate/cmd = open/close
    MQTT->>ESP: Forward command
    ESP->>Servo: openGate() hoặc closeGate()
    ESP->>MQTT: Publish smart_parking/gate/status
    MQTT->>API: Cập nhật gate status
    Web->>API: GET /api/gate/status
```

Lưu ý:

- Nếu MQTT offline, API trả `status = mqtt_offline`.
- Khi có cảnh báo cháy, ESP32 bỏ qua lệnh đóng cổng để đảm bảo thoát hiểm.

## 8. Luồng cập nhật trạng thái ô đỗ

```mermaid
sequenceDiagram
    participant ESP as ESP32
    participant MQTT as MQTT Broker
    participant API as Flask Backend
    participant Web as Dashboard
    participant Firebase as Firebase

    ESP->>ESP: Đọc IR1, IR2, IR3, IR4
    ESP->>MQTT: Publish smart_parking/slots JSON
    MQTT->>API: Backend nhận slots
    Web->>API: GET /api/slots
    alt Có dữ liệu MQTT
        API-->>Web: Trả slots realtime từ MQTT
    else Chưa có dữ liệu MQTT
        API->>Firebase: Đọc slots
        API-->>Web: Trả slots fallback
    end
```

Quy ước cảm biến:

- IR `LOW` = có xe = `occupied`.
- IR `HIGH` = trống = `empty`.

## 9. Luồng cảnh báo cháy

```mermaid
flowchart TD
    A["ESP32 đọc fire sensor"] --> B{"Phát hiện cháy/khói?"}
    B -- Có --> C["Mở barie nếu đang đóng"]
    C --> D["Bật buzzer"]
    D --> E["Publish fire/status = alert"]
    E --> F["Dashboard GET /api/fire/status"]
    F --> G["Hiện màn hình cảnh báo và phát âm thanh"]
    B -- Không --> H["Dừng buzzer"]
    H --> I["Publish fire/status = normal"]
```

Logic trên ESP32:

- Fire alert active thì barie được mở.
- Khi có alert, lệnh `close` từ MQTT bị bỏ qua.
- Dashboard poll `/api/fire/status` và hiện overlay cảnh báo nếu `alert = true`.

## 10. Luồng xem lịch sử

```mermaid
sequenceDiagram
    participant Web as Dashboard
    participant API as Flask API
    participant Firebase as Firebase

    Web->>API: GET /api/history
    API->>Firebase: Đọc parking_sessions
    API-->>Web: Danh sách lịch sử vào/ra

    Web->>API: GET /api/vehicles/{plate}/history
    API->>Firebase: Lọc parking_sessions theo plate
    API-->>Web: Lịch sử riêng của xe
```

Nguồn dữ liệu:

- `parking_sessions`: lưu đầy đủ phiên gửi xe.
- `current_parking`: cho biết xe nào đang trong bãi.

## 11. Luồng thông báo quét biển số

Backend tạo notification trong bộ nhớ RAM qua `_push_scan_notification()`:

- Thành công xe vào.
- Thành công xe ra.
- Xe chưa đăng ký.
- Xe hết hạn.
- Bãi hết chỗ.
- Quét trùng.
- Đang cooldown.

Dashboard gọi:

```text
GET /api/scan/notifications?after=<last_id>
```

Backend chỉ trả các notification mới hơn `after`. Notification được giữ tạm thời trong RAM, tối đa khoảng 5 phút và 30 item gần nhất.

## 12. Các trường hợp bị từ chối mở cổng

| Lý do | Điều kiện | Kết quả |
| --- | --- | --- |
| `invalid_plate` | Không đọc được biển số hợp lệ | Không mở cổng |
| `duplicate_event` | `event_id` đã xử lý gần đây | Không mở cổng |
| `cooldown` | Biển số vừa được xử lý trong 60 giây | Không mở cổng |
| `not_registered` | Biển số không có trong `registered_vehicles` | Không mở cổng |
| `expired` | Xe đã hết hạn đăng ký | Không mở cổng |
| `parking_full` | Không còn ô trống | Không mở cổng |
| `server_error` | Lỗi backend/Firebase/MQTT không mong muốn | Không mở cổng |
