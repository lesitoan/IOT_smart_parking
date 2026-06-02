# Tài liệu hệ thống Smart Parking

Thư mục này gồm các tài liệu Markdown giúp thành viên nhóm nắm nhanh project, các chức năng chính và luồng hoạt động của hệ thống bãi đỗ xe thông minh.

## Nên đọc theo thứ tự

1. [Tổng quan hệ thống](./tong-quan-he-thong.md)
   - Mô tả mục tiêu project, các thành phần chính, vai trò từng module và cấu trúc source code.

2. [Logic luồng chức năng](./logic-luong-chuc-nang.md)
   - Mô tả chi tiết các flow: đăng nhập, đăng ký xe, quét biển số, xe vào/ra, điều khiển barie, cập nhật ô đỗ, cảnh báo cháy.

3. [API và dữ liệu](./api-va-du-lieu.md)
   - Tổng hợp REST API, MQTT topics và cấu trúc dữ liệu trên Firebase Realtime Database.

## Tóm tắt nhanh

Hệ thống gồm 4 phần lớn:

- Web dashboard Flask: giao diện quản trị, xem camera, xem ô đỗ, lịch sử, đăng ký xe và điều khiển barie.
- Backend Python: xử lý API, kết nối Firebase, kết nối MQTT, xử lý logic xe vào/ra.
- Nhận diện biển số: đọc stream từ ESP32-CAM, dùng YOLO để phát hiện biển số và PaddleOCR để đọc ký tự.
- Phần cứng ESP32/ESP32-CAM: đọc cảm biến, điều khiển servo barie, LCD, buzzer, publish trạng thái qua MQTT và cung cấp stream camera.

## File code liên quan

- `Smart_Parking_ESP/run.py`: entry point chạy Flask app.
- `Smart_Parking_ESP/app/__init__.py`: khởi tạo Flask, Firebase và MQTT.
- `Smart_Parking_ESP/app/controllers/api.py`: các REST API cho web dashboard và xử lý biển số.
- `Smart_Parking_ESP/app/controllers/web.py`: route giao diện và camera stream.
- `Smart_Parking_ESP/app/services/entry_exit_service.py`: logic xử lý xe vào/ra và mở/đóng barie.
- `Smart_Parking_ESP/app/services/license_stream.py`: stream camera kèm nhận diện biển số trên web.
- `Smart_Parking_ESP/app/core/mqtt_client.py`: MQTT client phía server.
- `Smart_Parking_ESP/app/core/firebase.py`: kết nối Firebase.
- `Smart_Parking_ESP/app/models/*.py`: model thao tác dữ liệu Firebase.
- `Smart_Parking_ESP/arduino/smart_parking/smart_parking.ino`: code ESP32 điều khiển bãi xe.
- `Smart_Parking_ESP/arduino/smart_parking/esp_cam/esp_cam.ino`: code ESP32-CAM phát stream.
- `detect_license/index.py`: script nhận diện biển số độc lập, gửi kết quả về backend qua HTTP.
- `db.json`: dữ liệu mẫu cho Firebase.
