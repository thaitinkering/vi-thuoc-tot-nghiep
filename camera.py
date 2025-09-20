# camera.py
import cv2, time, numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

class CvLabel(QtWidgets.QLabel):
    def show_frame(self, bgr, scale=0.5):
        if bgr is None: return
        if scale != 1.0:
            bgr = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QtGui.QImage(rgb.data, w, h, ch*w, QtGui.QImage.Format.Format_RGB888)
        self.setPixmap(QtGui.QPixmap.fromImage(qimg))

class CameraReader(QtCore.QObject):
    frame_ready = QtCore.Signal(np.ndarray)
    status = QtCore.Signal(str)
    def __init__(self, src):
        super().__init__()
        self.src = src
        self.cap = None
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self._grab)
        self.fail = 0
    def open(self):
        is_url = isinstance(self.src, str)
        self.cap = cv2.VideoCapture(self.src, cv2.CAP_FFMPEG if is_url else 0)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.timer.start(15)
    @QtCore.Slot()
    def _grab(self):
        if self.cap is None: return
        ok, f = self.cap.read()
        if ok and f is not None:
            self.fail = 0
            self.frame_ready.emit(f)
            return
        self.fail += 1
        if self.fail >= 20:
            self.status.emit("reopen")
            try: self.cap.release()
            except: pass
            time.sleep(0.2)
            self.open()
            self.fail = 0
    def close(self):
        self.timer.stop()
        if self.cap:
            self.cap.release()
            self.cap = None
