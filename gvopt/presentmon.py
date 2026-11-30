"""Integración opcional con Intel PresentMon (open source, MIT) para medir FPS y
frametimes reales de CUALQUIER juego DirectX/Vulkan/OpenGL sin tocar su código.
Descarga: https://github.com/GameTechDev/PresentMon/releases  (PresentMon-x.y.z-x64.exe)
Colócalo en la carpeta tools/ o pásalo con --presentmon."""
import glob
import os
import shutil
import subprocess
import threading

import sys

ROOT = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# nombres de columna en PresentMon 2.x y 1.x
COLS = {
    "dt": ("FrameTime", "MsBetweenPresents"),
    "gpu_ms": ("GPUBusy", "MsGPUActive", "MsGPUBusy"),
    "cpu_ms": ("CPUBusy", "MsCPUBusy"),
    "latency_ms": ("DisplayLatency", "MsUntilDisplayed"),
    "time": ("TimeInMs", "CPUStartTimeInMs", "CPUStartTime", "TimeInSeconds"),
    "Runtime": ("Runtime", "PresentRuntime"),
    "PresentMode": ("PresentMode",),
    "SyncInterval": ("SyncInterval",),
    "AllowsTearing": ("AllowsTearing",),
    "sc": ("SwapChainAddress",),
    "pid": ("ProcessID",),
}
MS_TIME_COLS = ("TimeInMs", "CPUStartTimeInMs", "CPUStartTime")


def find_presentmon(explicit=None):
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    hits = sorted(glob.glob(os.path.join(ROOT, "tools", "PresentMon*.exe")))
    if hits:
        return hits[-1]
    for name in ("PresentMon.exe", "PresentMon"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class PresentMonReader(threading.Thread):
    def __init__(self, session, exe, process_name=None, pid=None):
        super().__init__(daemon=True)
        self.session, self.exe = session, exe
        self.process_name, self.pid = process_name, pid
        self.proc = None
        self._stopping = False

    def stop(self):
        self._stopping = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def run(self):
        args = [self.exe, "--output_stdout", "--no_console_stats", "--stop_existing_session",
                "--session_name", "GVOptimizer"]
        if self.pid:
            args += ["--process_id", str(self.pid)]
        else:
            args += ["--process_name", self.process_name]
        try:
            self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         text=True, bufsize=1, encoding="utf-8", errors="replace",
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.session.write("log", level="error", msg=f"No se pudo iniciar PresentMon: {e}", src="gvopt")
            return
        idx, unit, offset, modes = None, 1.0, None, {}
        for line in self.proc.stdout:
            if self._stopping:
                break
            cols = line.rstrip("\r\n").split(",")
            if cols and cols[0] == "Application":
                head = {c: i for i, c in enumerate(cols)}
                idx = {k: next((head[n] for n in names if n in head), None) for k, names in COLS.items()}
                tcol = cols[idx["time"]] if idx["time"] is not None else ""
                unit = 0.001 if tcol in MS_TIME_COLS else 1.0
                continue
            if not idx or idx["dt"] is None or len(cols) < len(idx):
                continue
            dt = _num(cols[idx["dt"]])
            if not dt or dt <= 0:
                continue
            rec = {"dt": round(dt, 3)}
            for k in ("gpu_ms", "cpu_ms", "latency_ms"):
                if idx[k] is not None:
                    v = _num(cols[idx[k]])
                    if v is not None:
                        rec[k] = round(v, 3)
            # PresentMon entrega por ráfagas: usamos su propio reloj alineado al de la sesión
            ts = None
            if idx["time"] is not None:
                t = _num(cols[idx["time"]])
                if t is not None:
                    t *= unit
                    if offset is None:
                        offset = self.session.now() - t
                    ts = t + offset
            # cada swap chain (ventana del juego, overlay, launcher...) se etiqueta por separado
            sc = f"{cols[idx['pid']] if idx['pid'] is not None else ''}:{cols[idx['sc']] if idx['sc'] is not None else ''}"
            rec["sc"] = sc
            mode = tuple(cols[idx[k]] if idx[k] is not None else "" for k in
                         ("Runtime", "PresentMode", "SyncInterval", "AllowsTearing"))
            if modes.get(sc) != mode:
                modes[sc] = mode
                self.session.write("mark", name="present_mode", runtime=mode[0], present_mode=mode[1],
                                   sync_interval=mode[2], tearing=mode[3], sc=sc, src="presentmon")
            self.session.write("present", ts=ts, **rec)
        err = ""
        if self.proc.poll() is not None and self.proc.stderr:
            err = self.proc.stderr.read().strip()
        if err and not self._stopping:
            self.session.write("log", level="error", src="gvopt",
                               msg="PresentMon terminó: " + err[:400] +
                                   " (suele requerir ejecutar como administrador)")
