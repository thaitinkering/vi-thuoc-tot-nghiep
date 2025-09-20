# stats.py
from PySide6 import QtWidgets
import matplotlib
matplotlib.use("QtAgg")
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

class StatsWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ok_cnt = 0
        self.ng_cnt = 0
        self.err_counts = {}

        self.lbl_total = QtWidgets.QLabel("Total: 0")
        self.lbl_ok = QtWidgets.QLabel("OK: 0")
        self.lbl_ng = QtWidgets.QLabel("NG: 0")

        self.fig = Figure(figsize=(4,3))
        self.canvas = FigureCanvas(self.fig)

        layout = QtWidgets.QVBoxLayout()
        layout.addWidget(self.lbl_total)
        layout.addWidget(self.lbl_ok)
        layout.addWidget(self.lbl_ng)
        layout.addWidget(self.canvas)
        self.setLayout(layout)

    def update_stats(self, result:str, err_type:str):
        if result=="OK": self.ok_cnt += 1
        else: self.ng_cnt += 1
        if result=="NG":
            for t in err_type.split(","):
                if t and t!="-":
                    self.err_counts[t] = self.err_counts.get(t,0)+1
        total = self.ok_cnt + self.ng_cnt
        self.lbl_total.setText(f"Total: {total}")
        self.lbl_ok.setText(f"OK: {self.ok_cnt}")
        self.lbl_ng.setText(f"NG: {self.ng_cnt}")
        self._draw_chart()

    def _draw_chart(self):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        if self.err_counts:
            labels = list(self.err_counts.keys())
            values = list(self.err_counts.values())
            ax.bar(labels, values, color="red")
            ax.set_title("Error types")
        self.canvas.draw()
