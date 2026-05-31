import os
import cv2
import time
import re
import uuid
import imutils
import numpy as np
import requests
from collections import defaultdict
from ultralytics import YOLO
from paddleocr import PaddleOCR

# =========================
# CONFIG
# =========================
STREAM_URL = "http://192.168.1.9"
BACKEND_URL = "http://127.0.0.1:5000"

CONF_THRES = 0.7
OCR_THRES = 0.80

COOLDOWN = 3
DETECT_EVERY = 2
OCR_EVERY = 2
INFER_WIDTH = 640
MIN_HITS = 3
PLATE_LOG_FILE = "plate_test_log.txt"
PLATE_CHECK_URL = f"{BACKEND_URL}/api/plate/check"
SHOW_WINDOW = os.getenv("SHOW_DETECT_WINDOW", "0") == "1"

os.makedirs("captures", exist_ok=True)

# =========================
# MODEL
# =========================
model = YOLO("best.pt")
ocr = PaddleOCR(use_angle_cls=True, lang='en')

cap = cv2.VideoCapture(STREAM_URL)
cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

whitelist = re.compile(r'[A-Z0-9]')

captured = set()
last_time = 0
frame_count = 0
last_results = []
last_text = ""
last_avg_conf = 0
last_box = None
plate_counts = defaultdict(int)
last_submit_time = 0
submitted_counts = defaultdict(int)


def send_plate_to_backend(plate_text, confidence):
    payload = {
        "event_id": str(uuid.uuid4()),
        "plate": plate_text,
        "confidence": float(round(confidence, 4)),
        "source": "detect_license"
    }
    try:
        res = requests.post(PLATE_CHECK_URL, json=payload, timeout=3)
        if res.ok:
            data = res.json()
            print(f"[BACKEND] plate={plate_text} ok={data.get('ok')} direction={data.get('direction')} registered={data.get('registered')} gate_opened={data.get('gate_opened')}")
        else:
            print(f"[BACKEND] HTTP {res.status_code}: {res.text}")
    except Exception as e:
        print(f"[BACKEND] request error: {e}")


print("🚀 Running ESP32-CAM Stable Capture...")
print(f"🔗 Backend plate check: {PLATE_CHECK_URL}")
print("ℹ️  SHOW_DETECT_WINDOW=1 để bật cửa sổ camera riêng. Mặc định stream hiển thị trên web Flask.")


# =========================
# LOOP
# =========================
while True:

    ret, frame = cap.read()
    if not ret:
        print("❌ Stream error")
        break

    frame_count += 1
    H, W = frame.shape[:2]
    cx, cy = W // 2, H // 2
    display = frame.copy()
    should_detect = frame_count % DETECT_EVERY == 0
    should_ocr = frame_count % OCR_EVERY == 0
    candidates = []

    if should_detect:
        infer_frame = imutils.resize(frame, width=INFER_WIDTH) if W > INFER_WIDTH else frame
        scale_x = W / infer_frame.shape[1]
        scale_y = H / infer_frame.shape[0]
        last_results = model(infer_frame, verbose=False)

        for r in last_results:
            if r.boxes is None:
                continue

            for i in range(len(r.boxes.cls)):
                if int(r.boxes.cls[i]) != 0:
                    continue

                conf = float(r.boxes.conf[i])
                if conf < CONF_THRES:
                    continue

                x1, y1, x2, y2 = map(int, r.boxes.xyxy[i])
                x1 = int(x1 * scale_x)
                y1 = int(y1 * scale_y)
                x2 = int(x2 * scale_x)
                y2 = int(y2 * scale_y)

                if x1 < 0 or y1 < 0 or x2 > W or y2 > H:
                    continue

                bw = x2 - x1
                bh = y2 - y1
                if bw < 70 or bh < 25:
                    continue

                bx = (x1 + x2) // 2
                by = (y1 + y2) // 2
                if abs(bx - cx) > W * 0.35 or abs(by - cy) > H * 0.35:
                    continue

                candidates.append((x1, y1, x2, y2, conf))

        last_box = max(candidates, key=lambda item: item[4]) if candidates else None

    if last_box:
        x1, y1, x2, y2, conf = last_box
        plate = frame[y1:y2, x1:x2]

        if should_ocr and plate.size != 0:
            res = ocr.ocr(cv2.cvtColor(plate, cv2.COLOR_BGR2RGB))
            text = ""
            confs = []

            if res and res[0]:
                for line in res[0]:
                    text += line[1][0]
                    confs.append(line[1][1])

            last_text = "".join(whitelist.findall(text))
            last_avg_conf = np.mean(confs) if confs else 0

        cv2.rectangle(display, (x1, y1), (x2, y2), (0, 255, 0), 2)

        if last_text:
            cv2.putText(display, last_text, (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1, (0, 255, 255), 2)

        if len(last_text) >= 5 and last_avg_conf >= OCR_THRES:
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            plate_counts[last_text] += 1
            with open(PLATE_LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"{ts}\t{last_text}\tconf={last_avg_conf:.3f}\thits={plate_counts[last_text]}\n")

            print(f"[OCR] {last_text} conf={last_avg_conf:.3f} hits={plate_counts[last_text]}")

            if plate_counts[last_text] >= MIN_HITS and (time.time() - last_submit_time >= COOLDOWN):
                send_plate_to_backend(last_text, last_avg_conf)
                last_submit_time = time.time()
                submitted_counts[last_text] += 1
                plate_counts[last_text] = 0

    if SHOW_WINDOW:
        display = imutils.resize(display, width=720)
        cv2.imshow("ESP32-CAM Stable ANPR", display)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

cap.release()
cv2.destroyAllWindows()
