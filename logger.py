# logger.py
import csv, os, time

class CSVLogger:
    def __init__(self, path="data/logs.csv"):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            with open(path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(["Time","ID","Result","Type","Score"])

    def write(self, blister_id, result, err_type, score):
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(
                [time.strftime("%Y-%m-%d %H:%M:%S"), blister_id, result, err_type, f"{score:.2f}"]
            )
