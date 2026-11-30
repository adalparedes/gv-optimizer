"""Sesión de captura: escribe cada registro en un archivo JSONL y guarda
buffers en memoria para el panel en vivo."""
import json
import os
import threading
import time
from array import array
from collections import Counter, deque

FRAME_TYPES = ("frame", "present")
EVENT_TYPES = ("event", "log", "mark")


class Session:
    def __init__(self, out_dir, meta):
        os.makedirs(out_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        name = meta.get("process") or "sesion"
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        self.path = os.path.join(out_dir, f"{stamp}_{safe}.jsonl")
        self.t0 = time.perf_counter()
        self.lock = threading.Lock()
        self.f = open(self.path, "w", encoding="utf-8")
        self.frames = deque(maxlen=30000)  # ~3 min a 160 FPS para el panel en vivo
        self.all_dt = {}  # frametimes de toda la sesión por swap chain (estadísticas globales)
        self.sys = deque(maxlen=300)
        self.events = deque(maxlen=200)
        self.counts = Counter()
        self.meta = dict(meta, started=time.strftime("%Y-%m-%d %H:%M:%S"))
        self.write("meta", **self.meta)

    def now(self):
        return round(time.perf_counter() - self.t0, 4)

    def write(self, type_, ts=None, **data):
        rec = {"ts": round(ts, 4) if ts is not None else self.now(), "type": type_, **data}
        line = json.dumps(rec, ensure_ascii=False)
        with self.lock:
            if self.f.closed:
                return rec
            self.f.write(line + "\n")
            self.counts[type_] += 1
            if type_ == "log":
                self.counts["log_" + str(data.get("level", "info"))] += 1
            if type_ in FRAME_TYPES:
                self.frames.append(rec)
                if data.get("dt"):
                    self.all_dt.setdefault(data.get("sc", type_), array("f")).append(data["dt"])
            elif type_ == "sys":
                self.sys.append(rec)
            elif type_ in EVENT_TYPES:
                self.events.append(rec)
        return rec

    def flush(self):
        with self.lock:
            if not self.f.closed:
                self.f.flush()

    def snapshot(self):
        with self.lock:
            return {
                "frames": list(self.frames),
                "sys": list(self.sys),
                "events": list(self.events),
                "counts": dict(self.counts),
            }

    def session_dts(self, sc=None):
        """Frametimes de toda la sesión del swap chain dado (o el que más frames tenga)."""
        with self.lock:
            if not self.all_dt:
                return []
            key = sc if sc in self.all_dt else max(self.all_dt, key=lambda k: len(self.all_dt[k]))
            return self.all_dt[key].tolist()

    def close(self):
        with self.lock:
            if not self.f.closed:
                self.f.close()


def load_records(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # línea cortada si el proceso murió a mitad de escritura
    return out
