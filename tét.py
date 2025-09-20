# app_no_yolo.py — Blister QC demo (không YOLO) + GUI + PLC + ADB forward
import os, sys, time, cv2, subprocess
import numpy as np
from collections import deque
from PySide6 import QtCore, QtWidgets

import config
from camera import CvLabel, CameraReader
from plc_comm import PLCComm
from stats import StatsWidget

# ── ADB helper (chỉ chạy khi dùng rtsp qua 127.0.0.1) ───────────────────────────
def ensure_adb_forward(port: int) -> bool:
    adb_path = getattr(config, "ADB_PATH", None)
    use_adb = getattr(config, "USE_ADB_FORWARD", True)
    if not use_adb or not adb_path or not os.path.exists(adb_path):
        return False
    try:
        subprocess.run([adb_path, "start-server"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([adb_path, "devices"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([adb_path, "forward", f"tcp:{port}", f"tcp:{port}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False

class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Blister QC — No-YOLO Test")
        self.resize(1280, 800)

        # FFmpeg options cho OpenCV nếu có
        ffopts = getattr(config, "OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
        if ffopts:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = ffopts

        # ── Tab Live QC ─────────────────────────────
        self.live = CvLabel()
        self.lbl_fps = QtWidgets.QLabel("FPS: -  Lat: - ms")
        self.lbl_cnt = QtWidgets.QLabel("OK: 0  NG: 0")
        self.btn_start = QtWidgets.QPushButton("Start")
        self.btn_stop  = QtWidgets.QPushButton("Stop")
        self.btn_snap  = QtWidgets.QPushButton("Snapshot")

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time","ID","Result","Type","Score"])
        self.table.horizontalHeader().setStretchLastSection(True)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.btn_start); top.addWidget(self.btn_stop); top.addWidget(self.btn_snap)
        top.addStretch(); top.addWidget(self.lbl_fps); top.addSpacing(20); top.addWidget(self.lbl_cnt)

        live_layout = QtWidgets.QVBoxLayout()
        live_layout.addLayout(top); live_layout.addWidget(self.live, 1); live_layout.addWidget(self.table, 1)
        live_tab = QtWidgets.QWidget(); live_tab.setLayout(live_layout)

        # ── Tab Statistics ─────────────────────────
        self.stats = StatsWidget()

        # ── Tabs ──────────────────────────────────
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(live_tab, "Live QC")
        self.tabs.addTab(self.stats, "Statistics")
        self.setCentralWidget(self.tabs)

        # ── Camera ─────────────────────────────────
        self.cam = None
        self.btn_start.clicked.connect(self.on_start)
        self.btn_stop.clicked.connect(self.on_stop)
        self.btn_snap.clicked.connect(self.on_snapshot)
        self.btn_snap.setShortcut("Space")

        # ── PLC (an toàn khi chưa có COM) ─────────
        self.plc = None
        try:
            if getattr(config, "COM_PORT", None):
                self.plc = PLCComm(port=config.COM_PORT, baudrate=config.BAUD, parity=config.PARITY)
                self.plc.start()
        except Exception as e:
            print(f"[PLC] Không mở được {getattr(config,'COM_PORT',None)}: {e}. Chạy không PLC.")
            self.plc = None

        self.timer_plc = QtCore.QTimer()
        self.timer_plc.timeout.connect(self._poll_plc)
        self.timer_plc.start(50)

        # ── State ─────────────────────────────────
        self.ok_cnt, self.ng_cnt, self.next_id = 0, 0, 1
        self._last_frame, self._last_det = None, []  # det để tương thích hàm cũ
        self._t_last = None
        self._fps_buf = deque(maxlen=30)

    # ── PLC Poll ─────────────────────────────────
    def _poll_plc(self):
        if not self.plc: return
        line = self.plc.get_line()
        if not line: return
        parts = line.split()
        if len(parts) >= 2 and parts[0].upper() == "TRIG":
            try: trig_id = int(parts[1])
            except: trig_id = self.next_id
            self._handle_trigger(trig_id)

    def _handle_trigger(self, trig_id: int):
        if self._last_frame is None:
            if self.plc: self.plc.send_line(f"RES {trig_id} NG NO_FRAME")
            return

        # Không YOLO → coi như không có lỗi, bạn chỉ test luồng ảnh
        dets = []      # giữ để tương thích
        result, err_type = self.decide_ok_ng(dets)
        best_score = 1.0 if result == "OK" else 0.0

        if result == "NG":
            self.ng_cnt += 1
            if getattr(config, "SAVE_NG_IMAGE", True):
                os.makedirs(config.SAVE_DIR_NG, exist_ok=True)
                fn = os.path.join(config.SAVE_DIR_NG,
                                  f"{time.strftime('%Y%m%d_%H%M%S')}_id{trig_id}.jpg")
                cv2.imwrite(fn, self._last_frame)
        else:
            self.ok_cnt += 1

        self.lbl_cnt.setText(f"OK: {self.ok_cnt}  NG: {self.ng_cnt}")
        self.append_log(trig_id, result, err_type, best_score)
        self.stats.update_stats(result, err_type)

        send_type = err_type if err_type and err_type != "-" else "OK"
        if self.plc:
            self.plc.send_line(f"RES {trig_id} {result} {send_type}")

    # ── Camera flow (không YOLO) ─────────────────
    @QtCore.Slot()
    def on_start(self):
        self.on_stop()
        src = config.CAM_SRC
        if isinstance(src, str) and src.startswith("rtsp://127.0.0.1"):
            ensure_adb_forward(getattr(config, "PORT", 1024))
        self.cam = CameraReader(src)
        self.cam.frame_ready.connect(self.on_frame)  # trực tiếp lên GUI
        self.cam.open()
        self._t_last = None
        self._fps_buf.clear()

    @QtCore.Slot()
    def on_stop(self):
        if self.cam:
            self.cam.close(); self.cam.deleteLater(); self.cam = None

    @QtCore.Slot(np.ndarray)
    def on_frame(self, frame: np.ndarray):
        # Tính FPS thô tại GUI
        t = time.time()
        if self._t_last is not None:
            dt = max(t - self._t_last, 1e-6)
            self._fps_buf.append(1.0 / dt)
        self._t_last = t
        fps = sum(self._fps_buf) / len(self._fps_buf) if self._fps_buf else 0.0

        # Latency không đo ở đây → đặt "-"
        self.live.show_frame(frame, getattr(config, "SCALE_PREVIEW", 0.5))
        self.lbl_fps.setText(f"FPS: {fps:.1f}  Lat: - ms")

        # Lưu frame cuối để Snapshot/PLC dùng
        self._last_frame = frame
        self._last_det = []  # không có detection

    # ── Logic OK/NG (giữ API cũ) ────────────────
    def decide_ok_ng(self, dets):
        # Không YOLO → luôn OK
        return ("OK", "-")

    def append_log(self, blister_id: int, result: str, err_type: str, score: float):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for c, val in enumerate([time.strftime("%H:%M:%S"), blister_id, result, err_type, f"{score:.2f}"]):
            self.table.setItem(row, c, QtWidgets.QTableWidgetItem(str(val)))
        if self.table.rowCount() > 20:
            self.table.removeRow(0)

    @QtCore.Slot()
    def on_snapshot(self):
        if self._last_frame is None: return
        self._handle_trigger(self.next_id)
        self.next_id += 1

    def closeEvent(self, e):
        try:
            if self.plc: self.plc.stop()
            if self.cam: self.cam.close()
        finally:
            super().closeEvent(e)

if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow(); win.show()
    sys.exit(app.exec())
