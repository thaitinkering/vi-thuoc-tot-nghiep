# ai/yolo_worker.py
import time, cv2, torch, numpy as np
from PySide6 import QtCore
from ultralytics import YOLO

class YoloWorker(QtCore.QObject):
    """
    Nhận frame BGR (numpy), chạy YOLOv8, trả frame đã vẽ + metrics.
    Dùng được cho live video; luôn xử lý KHUNG MỚI NHẤT.
    """
    result_ready = QtCore.Signal(np.ndarray, dict)  # (frame_annotated, {"fps":..., "lat_ms":...})

    def __init__(self, model_path: str, imgsz: int = 640, conf: float = 0.5, iou: float = 0.5):
        super().__init__()
        self.model = YOLO(model_path)
        self.imgsz = imgsz
        self.conf  = conf
        self.iou   = iou
        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.half = torch.cuda.is_available()  # FP16 chỉ khi có CUDA

        # warm-up nhanh để ổn định tốc độ
        dummy = np.zeros((imgsz, imgsz, 3), dtype=np.uint8)
        _ = self.model.predict(source=dummy, imgsz=imgsz, conf=conf, iou=iou,
                               device=self.device, half=self.half, verbose=False)

    @QtCore.Slot(np.ndarray)
    def infer(self, frame_bgr: np.ndarray):
        if frame_bgr is None or frame_bgr.size == 0:
            return
        t0 = time.perf_counter()
        r = self.model.predict(
            source=frame_bgr,
            imgsz=self.imgsz, conf=self.conf, iou=self.iou,
            device=self.device, half=self.half, verbose=False
        )[0]

        out = frame_bgr.copy()
        names = r.names
        for box, score, cls in zip(r.boxes.xyxy, r.boxes.conf, r.boxes.cls):
            x1, y1, x2, y2 = map(int, box)
            label = f"{names[int(cls)]}:{float(score):.2f}"
            cv2.rectangle(out, (x1, y1), (x2, y2), (0,255,0), 2)
            cv2.putText(out, label, (x1, max(0, y1-6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,255,0), 2)

        ms = (time.perf_counter() - t0) * 1000.0
        self.result_ready.emit(out, {"fps": round(1000.0/ms, 1), "lat_ms": round(ms, 1)})
