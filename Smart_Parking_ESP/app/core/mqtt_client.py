"""
app/core/mqtt_client.py
-----------------------
MQTT singleton cho Smart Parking.

- publish_gate(action)  : gửi lệnh open/close xuống ESP32
- get_gate_status()     : trả về trạng thái hiện tại của cổng
- get_slots()           : trả về dict trạng thái các ô đỗ
"""

import json
import threading
import paho.mqtt.client as mqtt
from config import Config
from app.services.entry_exit_service import process_plate_event

# ── Internal state (thread-safe qua lock) ──────────────────────────────────
_lock        = threading.Lock()
_gate_status = "unknown"   # "open" | "closed" | "unknown"
_slots: dict = {}          # {"slot1": "empty", "slot2": "occupied", ...}
_fire_status = "unknown"   # "alert" | "normal" | "unknown"
_client: mqtt.Client | None = None
_connected   = False


# ── Callbacks ──────────────────────────────────────────────────────────────
def _on_connect(client, userdata, flags, rc):
    global _connected
    if rc == 0:
        _connected = True
        print(f"✅ MQTT connected to {Config.MQTT_BROKER}")
        client.subscribe(Config.MQTT_TOPIC_GATE_STATUS)
        client.subscribe(Config.MQTT_TOPIC_SLOTS)
        client.subscribe(Config.MQTT_TOPIC_FIRE_STATUS)
        # Bỏ subscribe PLATE_EVENT vì module detect_license đã tự ghi DB
        # client.subscribe(Config.MQTT_TOPIC_PLATE_EVENT)
    else:
        _connected = False
        print(f"❌ MQTT connect failed, rc={rc}")


def _on_disconnect(client, userdata, rc):
    global _connected
    _connected = False
    print(f"⚠️  MQTT disconnected (rc={rc})")


def _on_message(client, userdata, msg):
    global _gate_status, _slots, _fire_status
    topic   = msg.topic
    payload = msg.payload.decode("utf-8", errors="ignore").strip()

    if topic == Config.MQTT_TOPIC_GATE_STATUS:
        with _lock:
            _gate_status = payload           # "open" hoặc "closed"
        print(f"[MQTT] Gate status: {payload}")

    elif topic == Config.MQTT_TOPIC_SLOTS:
        try:
            data = json.loads(payload)       # {"slot1":"empty","slot2":"occupied",...}
            with _lock:
                _slots.update(data)
            print(f"[MQTT] Slots update: {data}")
        except json.JSONDecodeError:
            print(f"[MQTT] Bad slots payload: {payload}")

    elif topic == Config.MQTT_TOPIC_FIRE_STATUS:
        status = "alert" if payload == "alert" else "normal"
        with _lock:
            _fire_status = status
        print(f"[MQTT] Fire status: {status}")

    # Bỏ xử lý PLATE_EVENT
    # elif topic == Config.MQTT_TOPIC_PLATE_EVENT:
    #     try:
    #         data = json.loads(payload)
    #         result = process_plate_event(data)
    #         if result.get("ok"):
    #             print(f"[MQTT] Plate processed: {result}")
    #         else:
    #             print(f"[MQTT] Plate skipped: {result}")
    #     except json.JSONDecodeError:
    #         print(f"[MQTT] Bad plate payload: {payload}")
    #     except Exception as e:
    #         print(f"[MQTT] Plate processing error: {e}")


# ── Public API ─────────────────────────────────────────────────────────────
def init_mqtt():
    """Khởi tạo và kết nối MQTT client (gọi 1 lần khi start Flask app)."""
    global _client
    if _client is not None:
        return  # đã init rồi

    try:
        # paho-mqtt >= 2.0
        _client = mqtt.Client(
            client_id=Config.MQTT_CLIENT_ID,
            callback_api_version=mqtt.CallbackAPIVersion.VERSION1
        )
    except AttributeError:
        # paho-mqtt < 2.0 fallback
        _client = mqtt.Client(client_id=Config.MQTT_CLIENT_ID)

    _client.on_connect    = _on_connect
    _client.on_disconnect = _on_disconnect
    _client.on_message    = _on_message
    _client.reconnect_delay_set(min_delay=1, max_delay=10)

    try:
        _client.connect_async(Config.MQTT_BROKER, Config.MQTT_PORT, keepalive=60)
        _client.loop_start()   # background thread
        print(f"🔌 MQTT connecting to {Config.MQTT_BROKER}:{Config.MQTT_PORT}…")
    except Exception as e:
        print(f"❌ MQTT init error: {e}")


def publish_gate(action: str) -> bool:
    """
    Gửi lệnh mở/đóng cổng.
    action: "open" | "close"
    Trả về True nếu publish thành công.
    """
    if _client is None or not _connected:
        print("⚠️  MQTT chưa kết nối, không thể publish gate command")
        return False
    result = _client.publish(Config.MQTT_TOPIC_GATE_CMD, action, qos=1)
    ok = result.rc == mqtt.MQTT_ERR_SUCCESS
    print(f"[MQTT] publish gate '{action}' → {'OK' if ok else 'FAIL'}")
    return ok


def get_gate_status() -> str:
    with _lock:
        return _gate_status


def get_slots() -> dict:
    with _lock:
        return dict(_slots)


def get_fire_status() -> str:
    with _lock:
        return _fire_status


def is_connected() -> bool:
    return _connected
