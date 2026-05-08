# Kế hoạch tích hợp `detect_license` ↔ `Smart_Parking_ESP`

## 1) Mục tiêu bạn muốn đạt

- Khi `detect_license` đọc được biển số, gửi dữ liệu sang `Smart_Parking_ESP`.
- Dữ liệu phải hiện lên bảng **Lịch sử ra vào** trên web.
- Phía `Smart_Parking_ESP` phải ghi DB đầy đủ và theo dõi được lúc xe **ra**.
- Khoanh vùng nguyên nhân MQTT hay bị disconnect: do ESP hay do server (`Smart_Parking_ESP`).

---

## 2) Hiện trạng code đang có

### `detect_license/`
- `detect_license/index.py` đang OCR + lưu ảnh local (`captures/...`), **chưa gửi MQTT/HTTP** sang hệ thống server.

### `Smart_Parking_ESP/`
- `app/core/mqtt_client.py` đang:
  - subscribe: `smart_parking/gate/status`, `smart_parking/slots`
  - publish: lệnh cổng `smart_parking/gate/cmd`
- `app/models/log.py` có `add_log(name, plate, direction)` để ghi Firebase logs.
- `app/controllers/api.py` đang có `GET /api/history` dựng lịch sử theo cặp `In` → `Out`.
- `arduino/smart_parking/smart_parking.ino` đang publish slot/gate và nhận lệnh mở/đóng cổng.

=> Nghĩa là phần "xương sống lịch sử" đã có, thiếu cầu nối từ module OCR sang server.

---

## 3) Hướng giải quyết phần gửi biển số từ `detect_license` sang `Smart_Parking_ESP`

## Phương án khuyến nghị: MQTT event-driven (đồng bộ với kiến trúc hiện tại)

### 3.1 Thêm topic mới cho biển số
- Topic đề xuất: `smart_parking/plate/event`
- Publisher: `detect_license`
- Subscriber: `Smart_Parking_ESP` (server Flask qua `mqtt_client.py`)

Payload JSON đề xuất:

```json
{
  "event_id": "uuid-123",
  "plate": "43A12345",
  "event_type": "IN_CANDIDATE",
  "camera_id": "cam_gate_in",
  "ts": "2026-05-08T03:00:00+07:00",
  "confidence": 0.91
}
```

### 3.2 Cập nhật `detect_license/index.py`
- Sau khi OCR ổn định (`STABLE_TIME`) và trước/hoặc sau khi lưu ảnh:
  - publish JSON lên topic `smart_parking/plate/event` (QoS 1, retain = false).
- Giữ `event_id` unique để chống ghi trùng.
- Có retry nhẹ (2-3 lần) nếu publish lỗi.

### 3.3 Cập nhật `Smart_Parking_ESP/app/core/mqtt_client.py`
- Subscribe thêm `smart_parking/plate/event`.
- Khi nhận message:
  - validate JSON + normalize biển số.
  - đẩy vào handler nghiệp vụ (ví dụ `process_plate_event(payload)`).

### 3.4 Tạo service xử lý nghiệp vụ vào/ra tại server
- Tạo file service mới (ví dụ `app/services/entry_exit_service.py`) để:
  - map biển số với member (`MemberModel`).
  - quyết định ghi `In` hay `Out`.
  - ghi `LogModel.add_log(...)`.
- Tránh viết logic này trong callback MQTT để dễ test, bảo trì.

---

## 4) Hướng giải quyết tracking lúc xe ra (Out)

Mục tiêu: khi xe ra thì ghi `direction="Out"` đúng xe, đúng thời điểm.

## Rule đề xuất (đủ dùng cho đồ án, dễ triển khai)

- Bước 1: nhận plate event (IN_CANDIDATE hoặc OUT_CANDIDATE).
- Bước 2: tra "phiên đang gửi" của biển số này (bản ghi gần nhất chưa có `Out`).
- Bước 3:
  - nếu chưa có phiên mở: ghi log `In`.
  - nếu đã có phiên mở và đủ điều kiện ra (xem bước 4): ghi log `Out`.
- Bước 4: điều kiện ra (nên kết hợp nhiều tín hiệu):
  - plate xuất hiện ở camera/cổng ra.
  - cảm biến cổng hoặc slot có thay đổi phù hợp.
  - khoảng thời gian tối thiểu từ lúc vào (ví dụ > 10 giây) để chống đảo trạng thái sai.

### Chống ghi sai/trùng
- Idempotency theo `event_id`.
- Cooldown theo biển số (ví dụ 5-10 giây không nhận lại cùng event_type).
- Normalize biển số trước khi compare (`upper`, bỏ dấu cách/dấu chấm/gạch).

---

## 5) Dữ liệu để bảng lịch sử web hiển thị đúng

Hiện `GET /api/history` đã dựng bảng từ logs theo cặp In/Out.  
Vì vậy chỉ cần đảm bảo bên xử lý MQTT ghi logs đúng chuẩn:

- In:
  - `{"plate":"43A12345","name":"Nguyen Van A","direction":"In","time":"..."}`
- Out:
  - `{"plate":"43A12345","name":"Nguyen Van A","direction":"Out","time":"..."}`

Frontend đang poll mỗi 3 giây, nên khi logs mới được ghi thì bảng tự cập nhật.

---

## 6) MQTT disconnect: do ESP hay do `Smart_Parking_ESP`?

Không thể kết luận 100% chỉ từ code, nhưng có thể khoanh vùng như sau:

## 6.1 Điểm rủi ro phía hạ tầng chung
- Đang dùng broker public `broker.hivemq.com`: dễ bị chập chờn/giới hạn hơn broker riêng.
- Nếu chạy nhiều instance cùng `client_id` cố định, broker sẽ đá client cũ.

## 6.2 Điểm rủi ro phía ESP (`smart_parking.ino`)
- Phụ thuộc chất lượng Wi-Fi tại board ESP (nguồn yếu/nhiễu sẽ rớt MQTT trước).
- Không có cơ chế ghi nguyên nhân disconnect chi tiết theo mã lỗi riêng lớp WiFi + MQTT.
- Hàm reconnect có retry nhưng vẫn nên log đầy đủ `WiFi.status()` + `mqttClient.state()`.

## 6.3 Điểm rủi ro phía server (`Smart_Parking_ESP`)
- `mqtt_client.py` hiện set `_connected=False` khi disconnect, nhưng chưa có telemetry chi tiết lý do rc.
- Chưa có health metric (số lần reconnect/giờ, thời gian downtime).

## 6.4 Kết luận thực tế cho dự án hiện tại
- Khả năng cao lỗi không nằm ở 1 phía duy nhất; thường là tổ hợp:
  - Wi-Fi ESP không ổn định + broker public.
  - client_id cố định bị trùng khi bật nhiều tiến trình.

---

## 7) Checklist debug để biết chính xác bên nào gây disconnect

1. Đổi tạm `client_id` unique theo timestamp trên cả ESP và server, test 2-4 giờ.
2. Ghi log có timestamp ở ESP:
   - WiFi status
   - `mqttClient.state()` khi fail connect/disconnect
3. Ghi log ở server:
   - `on_connect`, `on_disconnect` kèm rc và thời điểm
   - số lần reconnect
4. Chạy test tách biệt:
   - chỉ bật ESP + broker (tắt server): có rớt không?
   - chỉ bật server + broker (tắt ESP): có rớt không?
5. Nếu cả hai ổn khi chạy đơn lẻ nhưng lỗi khi chạy cùng lúc -> nghi trùng `client_id` hoặc broker giới hạn.
6. Nếu chỉ ESP rớt nhiều -> ưu tiên xử lý nguồn/WiFi/anten.
7. Nếu chỉ server rớt nhiều -> ưu tiên xử lý mạng máy chạy Flask hoặc cơ chế reconnect paho.

---

## 8) Lộ trình triển khai đề xuất (theo thứ tự)

1. Thêm topic `smart_parking/plate/event` và publish từ `detect_license`.
2. Subscribe + parse tại `Smart_Parking_ESP` MQTT client.
3. Viết service `entry_exit_service` để quyết định In/Out và ghi DB.
4. Thêm idempotency/cooldown chống duplicate.
5. Bổ sung logging reconnect + dashboard trạng thái MQTT.
6. (Khuyến nghị mạnh) Chuyển sang broker riêng (EMQX/Mosquitto) để ổn định demo.

---

## 9) Gợi ý mở rộng sau khi chạy ổn

- Thêm bảng `active_sessions` để tracking phiên gửi theo biển số (thay vì chỉ suy từ logs).
- Lưu ảnh snapshot vào cùng event để truy xuất đối soát.
- Thêm cơ chế xác nhận barrier đã mở/đóng thành công trước khi chốt Out.

