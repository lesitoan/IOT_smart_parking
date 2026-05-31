import os

class Config:
    # Firebase configuration
    FIREBASE_SERVICE_ACCOUNT_KEY = 'serviceAccountKey.json'
    FIREBASE_DATABASE_URL = 'https://smartpacking-58e95-default-rtdb.firebaseio.com/'

    # OCR settings (for camera_ocr.py)
    OCR_STREAM_URL = os.getenv("OCR_STREAM_URL", "http://192.168.1.9")
    OCR_SCAN_INTERVAL = 3  # seconds
    OCR_MIN_CONFIDENCE = 0.4

    # MQTT Broker (public HiveMQ — không cần cài đặt)
    MQTT_BROKER   = "broker.hivemq.com"
    MQTT_PORT     = 1883
    MQTT_CLIENT_ID = "smart_parking_server"

    # Topics
    MQTT_TOPIC_GATE_CMD    = "smart_parking/gate/cmd"     # server publish → ESP32 nhận
    MQTT_TOPIC_GATE_STATUS = "smart_parking/gate/status"  # ESP32 publish → server nhận
    MQTT_TOPIC_SLOTS       = "smart_parking/slots"        # ESP32 publish trạng thái ô đỗ
    MQTT_TOPIC_FIRE_STATUS = "smart_parking/fire/status"  # ESP32 publish trạng thái cháy
    MQTT_TOPIC_PLATE_EVENT = "smart_parking/plate/event"  # detect_license publish biển số
