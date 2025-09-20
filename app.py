# app.py — Blister QC với GUI + PLC + Tab thống kê + ADB forward an toàn
import os, sys, time, cv2, subprocess
import numpy as np
from PySide6 import QtCore, QtWidgets

import config
from camera import CvLabel, CameraReader
from yolo_worker import YoloWorker
from plc_comm import PLCComm
from stats import StatsWidget


# ── ADB helper: forward PC tcp:PORT -> PHONE tcp:PORT (giống code cũ) ──────────
def ensure_adb_forward(port: int) -> bool:
    adb_path = getattr(config, "ADB_PATH", None)
    use_adb  = getattr(config, "USE_ADB_FORWARD", True)
    if not use_adb or not adb_path or not os.path.exists(adb_path):
        return False
    try:
        subprocess.run([adb_path, "start-server"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([adb_path, "devices"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # GIỮ 1024->1024 (hoặc PORT->PORT) như bản chạy được trước đây
        subprocess.run([adb_path, "forward", f"tcp:{port}", f"tcp:{port}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Blister QC — Demo")
        self.resize(1280, 800)

        # FFmpeg options (nếu có trong config)
        ffopts = getattr(config, "OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
        if ffopts:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = ffopts

        # ── Tab Live QC ─────────────────────────────
        self.live = CvLabel()
        self.lbl_fps = QtWidgets.QLabel("FPS: -   Lat: - ms")
        self.lbl_cnt = QtWidgets.QLabel("OK: 0   NG: 0")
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

        # ── AI & Camera ───────────────────────────
        self.cam = None
        self.yolo = YoloWorker(config.MODEL, config.IMGsz, config.CONF, config.IOU)
        self.yolo.result_ready.connect(self.on_infer_done)

        self.btn_start.clicked.connect(self.on_start)
        self.btn_stop.clicked.connect(self.on_stop)
        self.btn_snap.clicked.connect(self.on_snapshot)
        self.btn_snap.setShortcut("Space")

        # ── PLC (bỏ qua nếu chưa có COM) ──────────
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
        self._last_frame, self._last_det = None, []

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

        dets = self._last_det
        result, err_type = self.decide_ok_ng(dets)
        best_score = max([d["conf"] for d in dets], default=(1.0 if result == "OK" else 0.0))

        if result == "NG":
            self.ng_cnt += 1
            if getattr(config, "SAVE_NG_IMAGE", True):
                os.makedirs(config.SAVE_DIR_NG, exist_ok=True)
                fn = os.path.join(config.SAVE_DIR_NG, f"{time.strftime('%Y%m%d_%H%M%S')}_id{trig_id}.jpg")
                cv2.imwrite(fn, self._last_frame)
        else:
            self.ok_cnt += 1
        self.lbl_cnt.setText(f"OK: {self.ok_cnt}   NG: {self.ng_cnt}")
        self.append_log(trig_id, result, err_type, best_score)

        self.stats.update_stats(result, err_type)
        send_type = err_type if err_type and err_type != "-" else "OK"
        if self.plc: self.plc.send_line(f"RES {trig_id} {result} {send_type}")

    # ── Camera / YOLO ───────────────────────────
    @QtCore.Slot()
    def on_start(self):
        self.on_stop()
        src = config.CAM_SRC
        if isinstance(src, str) and src.startswith("rtsp://127.0.0.1"):
            ensure_adb_forward(getattr(config, "PORT", 1024))
        self.cam = CameraReader(src)
        self.cam.frame_ready.connect(self.yolo.infer)
        self.cam.open()

    @QtCore.Slot()
    def on_stop(self):
        if self.cam:
            self.cam.close(); self.cam.deleteLater(); self.cam = None

    @QtCore.Slot(np.ndarray, dict)
    def on_infer_done(self, frame_annot, m):
        self.live.show_frame(frame_annot, getattr(config, "SCALE_PREVIEW", 0.5))
        self.lbl_fps.setText(f"FPS: {m.get('fps','-')}   Lat: {m.get('lat_ms','-')} ms")
        self._last_frame = frame_annot
        self._last_det   = m.get("detections", [])

    def decide_ok_ng(self, dets):
        types = [d["name"] for d in dets]
        ng_types = [t for t in types if t in config.NG_CLASSES]
        return ("NG", ",".join(sorted(set(ng_types)))) if ng_types else ("OK", "-")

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
