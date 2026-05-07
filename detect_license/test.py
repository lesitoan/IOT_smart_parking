
# import os
# os.environ["FLAGS_use_mkldnn"] = "0"

from ultralytics import YOLO
from paddleocr import PaddleOCR
import cv2
import imutils
import re

# Load image
image = cv2.imread("inputs/anh7.jpg")

# Initialize models
model = YOLO("best.pt")  # YOLO model for license plate detection
ocr = PaddleOCR(use_angle_cls=True, lang='en')  # OCR with angle correction

# Run YOLO inference
results = model(image)

for result in results:
    index_plates = (result.boxes.cls == 0).nonzero(as_tuple=True)[0]  # Assuming class 0 is license plate
    for idx  in  index_plates:
        conf = result.boxes.conf[idx].item()
        if conf > 0.7:
            xyxy = result.boxes.xyxy[idx].squeeze().tolist()
            x1,y1 = int(xyxy[0]), int(xyxy[1])
            x2,y2 = int(xyxy[2]), int(xyxy[3])
            plate_image = image[y1:y2, x1:x2]
            ocr_result = ocr.ocr(cv2.cvtColor(plate_image, cv2.COLOR_BGR2RGB))

            if ocr_result and ocr_result[0]:
                result_lines = ocr_result[0]

                texts = []
                boxes = []

                for line in result_lines:
                    box = line[0]
                    text = line[1][0]

                    boxes.append(box)
                    texts.append(text)
            left_to_right = sorted(
                zip(boxes, texts),
                key=lambda x: (min(pt[1] for pt in x[0]), min(pt[0] for pt in x[0])))
            # Filtrar por whitelist (solo letras mayúsculas y números)
            whitelist_pattern = re.compile(r'^[A-Z0-9]+$')
            left_to_right = ''.join([t for _, t in left_to_right])
            output_text = ''.join([t for t in left_to_right if whitelist_pattern.fullmatch(t)])
            cv2.imshow("Plate Image", plate_image)

            cv2.rectangle(image, (x1 - 10, y1 - 35), (x2 + 10, y2 - (y2-y1)), (0, 255, 0), -1)
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(image, output_text, (x1 -  7, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0,0,0), 2)
# Print detected boxes
# print(results[0].boxes)

# Show image
resized_image = imutils.resize(image, width=720)
cv2.imshow("Image", resized_image)

cv2.waitKey(0)
cv2.destroyAllWindows()