import os
import cv2
import time
import re
import imutils
import numpy as np
import requests
from ultralytics import YOLO
from paddleocr import PaddleOCR

# =========================
# CONFIG
# =========================
# Thay stream URL bằng ID camera mặc định (0 hoặc 1)
CAMERA_ID = 1
BACKEND_URL = "http://127.0.0.1:5000"

CONF_THRES = 0.7
OCR_THRES = 0.80

STABLE_TIME = 3.5
COOLDOWN = 3

os.makedirs("captures", exist_ok=True)

model = YOLO("best.pt")
ocr = PaddleOCR(use_angle_cls=True, lang='en')

# Dùng camera local
cap = cv2.VideoCapture(CAMERA_ID)
if not cap.isOpened():
    print("❌ Lỗi: Không thể mở webcam local (index 0).")
    exit()

whitelist = re.compile(r'[A-Z0-9]')

captured = set()
last_time = 0
stable_text = None
stable_start_time = 0

print("🚀 Running Local Webcam Capture Test...")

while True:
    ret, frame = cap.read()
    if not ret:
        print("❌ Webcam stream error")
        time.sleep(1)
        continue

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

            if x1 < 0 or y1 < 0 or x2 > W or y2 > H:
                continue

            bw = x2 - x1
            bh = y2 - y1

            if bw < 70 or bh < 25:
                continue

            # Mới test local, bỏ qua strict check tâm để dễ test với webcam
            # bx = (x1 + x2) // 2
            # by = (y1 + y2) // 2
            # if abs(bx - cx) > W * 0.35 or abs(by - cy) > H * 0.35:
            #     continue

            plate = frame[y1:y2, x1:x2]

            if plate.size == 0:
                continue

            res = ocr.ocr(cv2.cvtColor(plate, cv2.COLOR_BGR2RGB))

            text = ""
            confs = []

            if res and res[0]:
                for line in res[0]:
                    text += line[1][0]
                    confs.append(line[1][1])

            text = "".join(whitelist.findall(text))
            avg_conf = np.mean(confs) if confs else 0

            cv2.rectangle(display, (x1, y1), (x2, y2), (0, 255, 0), 2)

            if text:
                cv2.putText(display, text, (x1, y1 - 10),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            1, (0, 255, 255), 2)

            if len(text) < 5 or avg_conf < OCR_THRES:
                stable_text = None
                stable_start_time = 0
                continue

            now = time.time()

            if stable_text is None or text != stable_text:
                stable_text = text
                stable_start_time = now
                continue

            if now - stable_start_time >= STABLE_TIME:
                if text in captured or now - last_time < COOLDOWN:
                    stable_text = None
                    stable_start_time = 0
                    continue

                ts = time.strftime("%Y%m%d_%H%M%S")

                cv2.imwrite(f"captures/test_plate_{text}_{ts}.jpg", plate)

                full = display.copy()
                cv2.putText(full, f"TEST STABLE CAPTURE {text}", (50, 80),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 255), 3)

                cv2.imwrite(f"captures/test_full_{text}_{ts}.jpg", full)

                print("\n📸 STABLE CAPTURE (LOCAL TEST):", text)

                try:
                    res = requests.post(
                        f"{BACKEND_URL}/api/plate/entry",
                        json={"plate": text},
                        timeout=5
                    )
                    if res.status_code == 200:
                        data = res.json()
                        if data.get("status") == "success":
                            print(f"✅ Backend processed: {text} -> {data.get('action')}. Gate: {data.get('gate')}")
                        else:
                            print(f"ℹ️ Backend skipped: {text} -> {data.get('action')}")
                    else:
                        print(f"❌ Backend error: {res.status_code} - {res.text}")
                except Exception as e:
                    print(f"❌ Could not connect to backend: {e}")

                captured.add(text)
                last_time = now

                stable_text = None
                stable_start_time = 0

    display = imutils.resize(display, width=720)
    cv2.imshow("Local Webcam Test", display)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
