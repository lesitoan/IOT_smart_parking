# API và dữ liệu

Tài liệu này tổng hợp các API, MQTT topics và cấu trúc dữ liệu chính của project.

## 1. REST API

Base URL khi chạy local:

```text
http://127.0.0.1:5000
```

### Auth

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| POST | `/api/login` | Đăng nhập admin |

Request:

```json
{
  "username": "admin",
  "password": "123456"
}
```

Response thành công:

```json
{
  "status": "success"
}
```

### Gate

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| POST | `/api/gate/open` | Gửi lệnh mở barie qua MQTT |
| POST | `/api/gate/close` | Gửi lệnh đóng barie qua MQTT |
| GET | `/api/gate/status` | Lấy trạng thái barie và MQTT |

Response điều khiển gate:

```json
{
  "status": "success",
  "action": "open",
  "mqtt_action": "open",
  "auto_close_scheduled": false,
  "mqtt_connected": true
}
```

Nếu MQTT offline:

```json
{
  "status": "mqtt_offline",
  "action": "open",
  "mqtt_action": "open",
  "auto_close_scheduled": false,
  "mqtt_connected": false
}
```

### Slots

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| GET | `/api/slots` | Lấy trạng thái các ô đỗ |

Response:

```json
[
  {
    "id": "slot1",
    "label": "O01",
    "status": "empty"
  },
  {
    "id": "slot2",
    "label": "O02",
    "status": "occupied"
  }
]
```

Backend ưu tiên slots realtime từ MQTT. Nếu chưa có dữ liệu MQTT thì fallback sang Firebase `slots`, cuối cùng fallback static 4 ô trống.

### Fire

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| GET | `/api/fire/status` | Lấy trạng thái cảnh báo cháy |

Response:

```json
{
  "status": "normal",
  "alert": false,
  "mqtt_connected": true
}
```

Giá trị `status`:

- `normal`
- `alert`
- `unknown`

### Vehicles

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| GET | `/api/vehicles` | Lấy danh sách xe đã đăng ký |
| POST | `/api/vehicles/register` | Đăng ký xe mới |
| GET | `/api/vehicles/<plate>/history` | Lấy lịch sử vào/ra của một xe |
| DELETE | `/api/vehicles/<plate>` | Xóa xe đã đăng ký |

Request đăng ký xe:

```json
{
  "plate": "59A-12345",
  "owner_name": "Nguyen Van A",
  "vehicle_name": "Honda Vision",
  "duration_months": 1
}
```

Response đăng ký thành công:

```json
{
  "status": "success",
  "vehicle": {
    "id": "59A12345",
    "plate": "59A12345",
    "owner_name": "Nguyen Van A",
    "vehicle_name": "Honda Vision",
    "duration_months": 1,
    "expires_at": "2026-07-02",
    "status": "active",
    "created_at": "2026-06-02 15:00:00"
  }
}
```

Ghi chú:

- Biển số được chuẩn hóa thành chuỗi chỉ gồm A-Z và 0-9.
- `duration_months` chỉ nhận 1, 2, 3, 6, 12.
- Khi lấy danh sách xe, backend bổ sung:
  - `is_expired`: xe đã hết hạn hay chưa.
  - `parking_status`: `in` nếu xe đang trong bãi, `out` nếu đang ở ngoài.

### Plate check

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| POST | `/api/plate/check` | Nhận biển số từ OCR và xử lý vào/ra |
| POST | `/api/plate/entry` | Alias của `/api/plate/check` |

Request:

```json
{
  "event_id": "uuid-random",
  "plate": "59A12345",
  "confidence": 0.92,
  "source": "detect_license"
}
```

Response thành công:

```json
{
  "ok": true,
  "plate": "59A12345",
  "registered": true,
  "direction": "In",
  "gate_opened": true,
  "vehicle": {
    "id": "59A12345",
    "plate": "59A12345",
    "owner_name": "Nguyen Van A",
    "vehicle_name": "Honda Vision"
  },
  "session": {
    "id": "-FirebasePushId",
    "plate": "59A12345",
    "entry_time": "2026-06-02 15:00:00",
    "exit_time": "",
    "status": "In"
  },
  "confidence": 0.92
}
```

Response bị từ chối:

```json
{
  "ok": false,
  "plate": "59A12345",
  "registered": false,
  "reason": "not_registered",
  "gate_opened": false
}
```

Các `reason` có thể gặp:

- `invalid_plate`
- `duplicate_event`
- `cooldown`
- `not_registered`
- `expired`
- `parking_full`
- `server_error`

### History

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| GET | `/api/history` | Lấy lịch sử vào/ra tất cả xe |
| GET | `/api/history?plate=<plate>` | Lọc lịch sử theo biển số |
| GET | `/api/logs` | Endpoint legacy |

Response:

```json
[
  {
    "stt": 1,
    "plate": "59A12345",
    "name": "Nguyen Van A",
    "vehicle_name": "Honda Vision",
    "entry_time": "2026-06-02 15:00:00",
    "exit_time": "---",
    "status": "Đang đỗ"
  }
]
```

### Scan notifications

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| GET | `/api/scan/notifications?after=0` | Lấy thông báo quét biển số mới |

Response:

```json
[
  {
    "id": 1,
    "kind": "success",
    "title": "Xe vào thành công",
    "message": "Biển số 59A12345 đã vào bãi.",
    "plate": "59A12345",
    "direction": "In",
    "created_at": "2026-06-02 15:00:00"
  }
]
```

Giá trị `kind`:

- `success`
- `warning`
- `error`

## 2. Web routes

| Method | Endpoint | Mô tả |
| --- | --- | --- |
| GET | `/` | Render dashboard |
| GET | `/camera/detect-stream` | MJPEG stream có xử lý nhận diện biển số |
| GET | `/camera/debug` | Kiểm tra camera, model và thư viện OCR |

## 3. MQTT topics

Broker:

```text
broker.hivemq.com:1883
```

| Topic | Chiều | Payload | Mô tả |
| --- | --- | --- | --- |
| `smart_parking/gate/cmd` | Backend -> ESP32 | `open` hoặc `close` | Lệnh mở/đóng barie |
| `smart_parking/gate/status` | ESP32 -> Backend | `open` hoặc `closed` | Trạng thái barie |
| `smart_parking/slots` | ESP32 -> Backend | JSON slots | Trạng thái 4 ô đỗ |
| `smart_parking/fire/status` | ESP32 -> Backend | `alert` hoặc `normal` | Trạng thái cháy/khói |
| `smart_parking/plate/event` | Dự phòng | JSON plate event | Topic có khai báo nhưng backend hiện không subscribe xử lý |

Payload slots:

```json
{
  "slot1": "empty",
  "slot2": "occupied",
  "slot3": "empty",
  "slot4": "occupied"
}
```

## 4. Firebase Realtime Database

### `admins`

Dùng cho đăng nhập dashboard.

```json
{
  "admins": {
    "admin": {
      "username": "admin",
      "password": "123456",
      "role": "admin",
      "name": "Administrator"
    }
  }
}
```

### `registered_vehicles`

Nguồn dữ liệu chính của xe đã đăng ký.

```json
{
  "registered_vehicles": {
    "59A12345": {
      "plate": "59A12345",
      "owner_name": "Nguyen Van A",
      "vehicle_name": "Honda Vision",
      "duration_months": 1,
      "expires_at": "2026-07-02",
      "status": "active",
      "created_at": "2026-06-02 15:00:00"
    }
  }
}
```

### `members`

Nhánh dữ liệu tương thích với logic cũ.

```json
{
  "members": {
    "Nguyen Van A": {
      "phone": "",
      "plate": "59A12345",
      "vehicle_name": "Honda Vision",
      "duration_months": 1,
      "expires_at": "2026-07-02"
    }
  }
}
```

### `current_parking`

Danh sách xe đang trong bãi.

```json
{
  "current_parking": {
    "59A12345": {
      "plate": "59A12345",
      "owner_name": "Nguyen Van A",
      "vehicle_name": "Honda Vision",
      "session_id": "-FirebasePushId",
      "entry_time": "2026-06-02 15:00:00",
      "status": "in"
    }
  }
}
```

### `parking_sessions`

Lưu lịch sử phiên gửi xe.

```json
{
  "parking_sessions": {
    "-FirebasePushId": {
      "plate": "59A12345",
      "owner_name": "Nguyen Van A",
      "vehicle_name": "Honda Vision",
      "entry_time": "2026-06-02 15:00:00",
      "exit_time": "",
      "status": "In"
    }
  }
}
```

Khi xe ra:

- Cập nhật `exit_time`.
- Cập nhật `status = "Out"`.
- Xóa xe khỏi `current_parking/{plate}`.

### `slots`

Fallback khi backend chưa có dữ liệu slots realtime từ MQTT.

```json
{
  "slots": {
    "slot1": {
      "status": "empty"
    },
    "slot2": {
      "status": "occupied"
    }
  }
}
```

### `logs`

Nhánh legacy cho endpoint `/api/logs` và code cũ `camera_ocr.py`.

```json
{
  "logs": {
    "sample_log_001": {
      "time": "2026-05-14 09:00:00",
      "name": "Nguyen Van A",
      "plate": "59A12345",
      "direction": "In"
    }
  }
}
```

## 5. Biến môi trường/cấu hình quan trọng

Trong `Smart_Parking_ESP/config.py`:

| Biến | Mô tả | Giá trị mặc định |
| --- | --- | --- |
| `FIREBASE_SERVICE_ACCOUNT_KEY` | File service account Firebase | `serviceAccountKey.json` |
| `FIREBASE_DATABASE_URL` | URL Realtime Database | `https://smartpacking-58e95-default-rtdb.firebaseio.com/` |
| `OCR_STREAM_URL` | URL stream ESP32-CAM | `http://192.168.1.7` |
| `OCR_SCAN_INTERVAL` | Chu kỳ quét trong code OCR cũ | `3` |
| `OCR_MIN_CONFIDENCE` | Độ tin cậy tối thiểu của OCR cũ | `0.4` |
| `MQTT_BROKER` | MQTT broker | `broker.hivemq.com` |
| `MQTT_PORT` | MQTT port | `1883` |

Trong `license_stream.py`, có thể override bằng environment variables:

| Biến | Mặc định | Mô tả |
| --- | --- | --- |
| `LICENSE_CONF_THRES` | `0.7` | Ngưỡng confidence YOLO |
| `LICENSE_OCR_THRES` | `0.80` | Ngưỡng confidence OCR |
| `LICENSE_COOLDOWN` | `3` | Cooldown submit OCR |
| `LICENSE_DETECT_EVERY` | `8` | Số frame mới detect 1 lần |
| `LICENSE_OCR_EVERY` | `16` | Số frame mới OCR 1 lần |
| `LICENSE_INFER_WIDTH` | `416` | Chiều rộng frame khi infer |
| `LICENSE_STREAM_WIDTH` | `640` | Chiều rộng frame stream về web |
| `LICENSE_JPEG_QUALITY` | `70` | Chất lượng JPEG |
| `LICENSE_MIN_HITS` | `2` | Số lần nhận diện lặp lại trước khi xử lý |

## 6. Lưu ý cho thành viên phát triển

- Muốn sửa logic vào/ra thì xem `entry_exit_service.py` trước.
- Muốn thêm API cho dashboard thì sửa `controllers/api.py`.
- Muốn sửa giao diện thì sửa `templates/index.html`.
- Muốn sửa topic MQTT hoặc broker thì sửa đồng bộ cả `config.py` và `smart_parking.ino`.
- Muốn sửa IP camera thì sửa `OCR_STREAM_URL` trong `config.py` hoặc biến môi trường.
- Muốn đổi số ô đỗ từ 4 lên nhiều hơn thì cần sửa cả ESP32 publish slots, backend `/api/slots`, logic `_has_empty_parking_slot()` và giao diện slots.
