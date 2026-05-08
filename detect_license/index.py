import os
import cv2
import time
import re
import json
import uuid
import imutils
import numpy as np
import paho.mqtt.client as mqtt
from ultralytics import YOLO
from paddleocr import PaddleOCR

# =========================
# CONFIG
# =========================
STREAM_URL = "http://192.168.53.153"
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_CLIENT_ID = f"detect_license_{uuid.uuid4().hex[:8]}"
MQTT_TOPIC_PLATE_EVENT = "smart_parking/plate/event"

CONF_THRES = 0.7
OCR_THRES = 0.80

STABLE_TIME = 3.5   # ⬅️ ổn định 3–4 giây mới chụp
COOLDOWN = 3

os.makedirs("captures", exist_ok=True)

# =========================
# MODEL
# =========================
model = YOLO("best.pt")
ocr = PaddleOCR(use_angle_cls=True, lang='en')

cap = cv2.VideoCapture(STREAM_URL)
mqtt_client = mqtt.Client(client_id=MQTT_CLIENT_ID)
mqtt_client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
mqtt_client.loop_start()

whitelist = re.compile(r'[A-Z0-9]')

captured = set()
last_time = 0

# =========================
# STABILITY VARIABLES
# =========================
stable_text = None
stable_start_time = 0


print("🚀 Running ESP32-CAM Stable Capture...")


# =========================
# LOOP
# =========================
while True:

    ret, frame = cap.read()
    if not ret:
        print("❌ Stream error")
        break

    H, W = frame.shape[:2]
    cx, cy = W // 2, H // 2

    display = frame.copy()

    results = model(frame)

    for r in results:

        if r.boxes is None:
            continue

        for i in range(len(r.boxes.cls)):

            if int(r.boxes.cls[i]) != 0:
                continue

            conf = float(r.boxes.conf[i])
            if conf < CONF_THRES:
                continue

            x1, y1, x2, y2 = map(int, r.boxes.xyxy[i])

            # =========================
            # 1. NOT CUT
            # =========================
            if x1 < 0 or y1 < 0 or x2 > W or y2 > H:
                continue

            bw = x2 - x1
            bh = y2 - y1

            # =========================
            # 2. SIZE CHECK
            # =========================
            if bw < 70 or bh < 25:
                continue

            # =========================
            # 3. CENTER CHECK (soft)
            # =========================
            bx = (x1 + x2) // 2
            by = (y1 + y2) // 2

            if abs(bx - cx) > W * 0.35:
                continue

            if abs(by - cy) > H * 0.35:
                continue

            plate = frame[y1:y2, x1:x2]

            if plate.size == 0:
                continue

            # =========================
            # 4. OCR
            # =========================
            res = ocr.ocr(cv2.cvtColor(plate, cv2.COLOR_BGR2RGB))

            text = ""
            confs = []

            if res and res[0]:
                for line in res[0]:
                    text += line[1][0]
                    confs.append(line[1][1])

            text = "".join(whitelist.findall(text))
            avg_conf = np.mean(confs) if confs else 0

            # =========================
            # DRAW
            # =========================
            cv2.rectangle(display, (x1, y1), (x2, y2), (0, 255, 0), 2)

            if text:
                cv2.putText(display, text, (x1, y1 - 10),
cv2.FONT_HERSHEY_SIMPLEX,
                            1, (0, 255, 255), 2)

            # =========================
            # VALIDATION
            # =========================
            if len(text) < 5:
                stable_text = None
                stable_start_time = 0
                continue

            if avg_conf < OCR_THRES:
                stable_text = None
                stable_start_time = 0
                continue

            now = time.time()

            # =========================
            # STABLE LOGIC (3–4s)
            # =========================
            if stable_text is None:
                stable_text = text
                stable_start_time = now
                continue

            if text != stable_text:
                stable_text = text
                stable_start_time = now
                continue

            # =========================
            # READY TO CAPTURE
            # =========================
            if now - stable_start_time >= STABLE_TIME:

                if text in captured:
                    stable_text = None
                    stable_start_time = 0
                    continue

                if now - last_time < COOLDOWN:
                    stable_text = None
                    stable_start_time = 0
                    continue

                ts = time.strftime("%Y%m%d_%H%M%S")

                cv2.imwrite(f"captures/plate_{text}_{ts}.jpg", plate)

                full = display.copy()
                cv2.putText(full,
                            f"STABLE CAPTURE {text}",
                            (50, 80),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            1.5,
                            (0, 0, 255),
                            3)

                cv2.imwrite(f"captures/full_{text}_{ts}.jpg", full)

                print("📸 STABLE CAPTURE:", text)
                event = {
                    "event_id": str(uuid.uuid4()),
                    "plate": text,
                    "event_type": "PLATE_DETECTED",
                    "camera_id": "cam_gate",
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "confidence": float(round(avg_conf, 4))
                }
                mqtt_client.publish(
                    MQTT_TOPIC_PLATE_EVENT,
                    json.dumps(event),
                    qos=1,
                    retain=False
                )
                print("📡 MQTT SENT:", event)

                captured.add(text)
                last_time = now

                stable_text = None
                stable_start_time = 0

    # =========================
    # SHOW
    # =========================
    display = imutils.resize(display, width=720)
    cv2.imshow("ESP32-CAM Stable ANPR", display)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
mqtt_client.loop_stop()
mqtt_client.disconnect()