# plc_comm.py — Giao tiếp nối tiếp PC ↔ PLC Shihlin (RS422/USB)
import serial, threading, queue, time

class PLCComm:
    """
    Giao thức text 1 dòng/ký tự \n:
      PLC → PC:  TRIG <id>\n
      PC  → PLC: RES <id> <OK|NG> <type>\n
    """
    def __init__(self, port="COM7", baudrate=9600, parity="N", timeout=0.1):
        self.cfg = dict(port=port, baudrate=baudrate, bytesize=8,
                        parity=parity, stopbits=1, timeout=timeout)
        self.ser = None
        self.rx = queue.Queue()
        self._run = False

    # — low-level —
    def _open(self):
        if self.ser and self.ser.is_open: return
        self.ser = serial.Serial(**self.cfg)

    def _close(self):
        if self.ser and self.ser.is_open:
            try: self.ser.close()
            except: pass

    # — public —
    def start(self):
        self._open()
        self._run = True
        threading.Thread(target=self._listen, daemon=True).start()

    def stop(self):
        self._run = False
        self._close()

    def get_line(self):
        try: return self.rx.get_nowait()
        except queue.Empty: return None

    def send_line(self, s: str):
        if not s.endswith("\n"): s += "\n"
        try:
            self._open()
            self.ser.write(s.encode())
            self.ser.flush()
            return True
        except Exception:
            return False

    # — background read —
    def _listen(self):
        while self._run:
            try:
                self._open()
                line = self.ser.readline()
                if line:
                    self.rx.put(line.decode(errors="ignore").strip())
                else:
                    time.sleep(0.01)
            except Exception:
                time.sleep(0.5)  # retry on cable unplug

if __name__ == "__main__":
    plc = PLCComm(port="COM7", baudrate=9600)  # đổi cho đúng
    plc.start()
    print("Listening. Ctrl+C to exit.")
    try:
        while True:
            m = plc.get_line()
            if m: print("PLC ->", m)
            time.sleep(0.05)
    except KeyboardInterrupt:
        plc.stop()
