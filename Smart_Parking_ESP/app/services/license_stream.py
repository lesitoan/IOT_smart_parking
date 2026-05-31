import os
import re
import time
import uuid
from collections import defaultdict

os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

import cv2
import imutils
import numpy as np

from app.services.entry_exit_service import process_plate_event
from config import Config


BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
MODEL_PATH = os.path.join(BASE_DIR, "detect_license", "best.pt")

CONF_THRES = float(os.getenv("LICENSE_CONF_THRES", "0.7"))
OCR_THRES = float(os.getenv("LICENSE_OCR_THRES", "0.80"))
COOLDOWN = float(os.getenv("LICENSE_COOLDOWN", "3"))
DETECT_EVERY = int(os.getenv("LICENSE_DETECT_EVERY", "8"))
OCR_EVERY = int(os.getenv("LICENSE_OCR_EVERY", "16"))
INFER_WIDTH = int(os.getenv("LICENSE_INFER_WIDTH", "416"))
STREAM_WIDTH = int(os.getenv("LICENSE_STREAM_WIDTH", "640"))
JPEG_QUALITY = int(os.getenv("LICENSE_JPEG_QUALITY", "70"))
MIN_HITS = int(os.getenv("LICENSE_MIN_HITS", "2"))

_model = None
_ocr = None
_whitelist = re.compile(r"[A-Z0-9]")


def _get_model():
    global _model
    if _model is None:
        from ultralytics import YOLO

        _model = YOLO(MODEL_PATH)
    return _model


def _get_ocr():
    global _ocr
    if _ocr is None:
        from paddleocr import PaddleOCR

        _ocr = PaddleOCR(use_angle_cls=True, lang="en")
    return _ocr


def _jpeg_frame(frame):
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        return None
    return (
        b"--frame\r\n"
        b"Content-Type: image/jpeg\r\n\r\n" + buffer.tobytes() + b"\r\n"
    )


def _status_frame(message):
    frame = np.zeros((360, 720, 3), dtype=np.uint8)
    y = 155
    for line in str(message).splitlines():
        cv2.putText(frame, line[:70], (35, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (180, 180, 180), 2)
        y += 36
    return frame


def get_camera_debug_info():
    info = {
        "stream_url": Config.OCR_STREAM_URL,
        "model_path": MODEL_PATH,
        "model_exists": os.path.exists(MODEL_PATH),
    }

    cap = cv2.VideoCapture(Config.OCR_STREAM_URL)
    info["camera_opened"] = cap.isOpened()
    ret, _ = cap.read()
    info["camera_read_ok"] = bool(ret)
    cap.release()

    try:
        import ultralytics  # noqa: F401
        info["ultralytics_import"] = "ok"
    except Exception as e:
        info["ultralytics_import"] = str(e)

    try:
        import paddleocr  # noqa: F401
        info["paddleocr_import"] = "ok"
    except Exception as e:
        info["paddleocr_import"] = str(e)

    return info


def generate_license_frames():
    cap = None

    plate_counts = defaultdict(int)
    frame_count = 0
    last_box = None
    last_text = ""
    last_avg_conf = 0
    last_submit_time = 0

    try:
        loading = _jpeg_frame(_status_frame("Dang tai model AI...\nVui long cho vai giay"))
        if loading:
            yield loading

        try:
            print(
                "[CAMERA] detect stream config: "
                f"detect_every={DETECT_EVERY}, ocr_every={OCR_EVERY}, "
                f"infer_width={INFER_WIDTH}, stream_width={STREAM_WIDTH}, jpeg_quality={JPEG_QUALITY}"
            )
            model = _get_model()
            ocr = _get_ocr()
        except Exception as e:
            print(f"[CAMERA] model init error: {e}")
            while True:
                jpeg = _jpeg_frame(_status_frame(f"Loi tai model/OCR:\n{e}"))
                if jpeg:
                    yield jpeg
                time.sleep(2)

        while True:
            if cap is None or not cap.isOpened():
                cap = cv2.VideoCapture(Config.OCR_STREAM_URL)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            ret, frame = cap.read()
            if not ret:
                cap.release()
                cap = None
                jpeg = _jpeg_frame(_status_frame("Camera chua ket noi"))
                if jpeg:
                    yield jpeg
                time.sleep(1)
                continue

            frame_count += 1
            h, w = frame.shape[:2]
            cx, cy = w // 2, h // 2
            display = frame.copy()
            should_detect = frame_count % DETECT_EVERY == 0
            should_ocr = frame_count % OCR_EVERY == 0
            candidates = []

            if should_detect:
                infer_frame = imutils.resize(frame, width=INFER_WIDTH) if w > INFER_WIDTH else frame
                scale_x = w / infer_frame.shape[1]
                scale_y = h / infer_frame.shape[0]
                results = model(infer_frame, verbose=False)

                for result in results:
                    if result.boxes is None:
                        continue

                    for i in range(len(result.boxes.cls)):
                        if int(result.boxes.cls[i]) != 0:
                            continue

                        conf = float(result.boxes.conf[i])
                        if conf < CONF_THRES:
                            continue

                        x1, y1, x2, y2 = map(int, result.boxes.xyxy[i])
                        x1 = int(x1 * scale_x)
                        y1 = int(y1 * scale_y)
                        x2 = int(x2 * scale_x)
                        y2 = int(y2 * scale_y)

                        if x1 < 0 or y1 < 0 or x2 > w or y2 > h:
                            continue

                        bw = x2 - x1
                        bh = y2 - y1
                        if bw < 70 or bh < 25:
                            continue

                        bx = (x1 + x2) // 2
                        by = (y1 + y2) // 2
                        if abs(bx - cx) > w * 0.35 or abs(by - cy) > h * 0.35:
                            continue

                        candidates.append((x1, y1, x2, y2, conf))

                last_box = max(candidates, key=lambda item: item[4]) if candidates else None

            if last_box:
                x1, y1, x2, y2, conf = last_box
                plate = frame[y1:y2, x1:x2]

                if should_ocr and plate.size != 0:
                    ocr_result = ocr.ocr(cv2.cvtColor(plate, cv2.COLOR_BGR2RGB))
                    text = ""
                    confs = []

                    if ocr_result and ocr_result[0]:
                        for line in ocr_result[0]:
                            text += line[1][0]
                            confs.append(line[1][1])

                    last_text = "".join(_whitelist.findall(text))
                    last_avg_conf = np.mean(confs) if confs else 0

                cv2.rectangle(display, (x1, y1), (x2, y2), (0, 255, 0), 2)

                if last_text:
                    label = f"{last_text} {last_avg_conf:.2f}"
                    cv2.putText(display, label, (x1, max(30, y1 - 10)),
                                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)

                if len(last_text) >= 5 and last_avg_conf >= OCR_THRES:
                    plate_counts[last_text] += 1
                    print(f"[OCR] {last_text} conf={last_avg_conf:.3f} hits={plate_counts[last_text]}")

                    if plate_counts[last_text] >= MIN_HITS and (time.time() - last_submit_time >= COOLDOWN):
                        result = process_plate_event({
                            "event_id": str(uuid.uuid4()),
                            "plate": last_text,
                            "confidence": float(round(last_avg_conf, 4)),
                            "source": "web_detect_stream"
                        })
                        print(
                            f"[BACKEND] plate={last_text} ok={result.get('ok')} "
                            f"direction={result.get('direction')} registered={result.get('registered')} "
                            f"gate_opened={result.get('gate_opened')}"
                        )
                        last_submit_time = time.time()
                        plate_counts[last_text] = 0

            display = imutils.resize(display, width=STREAM_WIDTH)
            jpeg = _jpeg_frame(display)
            if jpeg:
                yield jpeg
    finally:
        if cap is not None:
            cap.release()
