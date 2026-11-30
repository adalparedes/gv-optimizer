"""Colector externo: CPU, RAM, hilos, handles, disco y GPU del proceso del juego.
No necesita modificar el juego."""
import threading
import time

import psutil

try:
    from .pdh import GpuCounters
except Exception:  # no Windows o sin PDH
    GpuCounters = None


def find_process(name=None, pid=None):
    if pid:
        try:
            return psutil.Process(pid)
        except psutil.NoSuchProcess:
            return None
    if name:
        target = name.lower()
        if not target.endswith(".exe"):
            target_alt = target + ".exe"
        else:
            target_alt = target
        best = None
        for p in psutil.process_iter(["name", "memory_info"]):
            pname = (p.info["name"] or "").lower()
            if pname in (target, target_alt):
                # si hay varios (launcher + juego) nos quedamos con el que más RAM usa
                if best is None or p.info["memory_info"].rss > best.info["memory_info"].rss:
                    best = p
        return best
    return None


class SystemCollector(threading.Thread):
    def __init__(self, session, name=None, pid=None, interval=0.5):
        super().__init__(daemon=True)
        self.session, self.name, self.pid, self.interval = session, name, pid, interval
        self.stop_evt = threading.Event()
        self.process_ended = threading.Event()
        self.proc = None
        self.prev_threads = {}
        self.prev_io = None
        self.prev_t = None
        self.gpu = None
        self.warned = set()

    def stop(self):
        self.stop_evt.set()

    def _warn_once(self, key, msg):
        if key not in self.warned:
            self.warned.add(key)
            self.session.write("log", level="warning", msg=msg, src="gvopt")

    def _ensure_proc(self):
        if self.proc is not None:
            try:
                if self.proc.is_running() and self.proc.status() != psutil.STATUS_ZOMBIE:
                    return self.proc
            except psutil.Error:
                pass
            self.session.write("mark", name="proceso_terminado", src="gvopt")
            self.proc = None
            self.process_ended.set()
            return None
        if self.name or self.pid:
            p = find_process(self.name, self.pid)
            if p:
                self.proc = p
                self.prev_threads, self.prev_io = {}, None
                p.cpu_percent(None)
                self.session.write("mark", name="proceso_detectado", pid=p.pid,
                                   exe=_safe(lambda: p.exe()), src="gvopt")
                self.process_ended.clear()
        return self.proc

    def run(self):
        if GpuCounters:
            try:
                self.gpu = GpuCounters()
            except Exception as e:
                self._warn_once("gpu", f"Contadores de GPU no disponibles: {e}")
        psutil.cpu_percent(percpu=True)
        ncpu = psutil.cpu_count() or 1
        flush_at = 0
        while not self.stop_evt.is_set():
            now = time.perf_counter()
            dt = (now - self.prev_t) if self.prev_t else self.interval
            self.prev_t = now
            percpu = psutil.cpu_percent(percpu=True)
            vm = psutil.virtual_memory()
            s = {
                "cpu": round(sum(percpu) / len(percpu), 1),
                "cpu_core_max": round(max(percpu), 1),
                "sys_ram_pct": vm.percent,
            }
            p = self._ensure_proc()
            if p:
                try:
                    with p.oneshot():
                        mi = p.memory_info()
                        s["cpu_proc"] = round(p.cpu_percent(None) / ncpu, 1)
                        s["ram_mb"] = round(mi.rss / 1048576, 1)
                        s["private_mb"] = round(getattr(mi, "private", mi.vms) / 1048576, 1)
                        s["threads"] = p.num_threads()
                        s["handles"] = _safe(p.num_handles)
                        io = _safe(p.io_counters)
                        if io:
                            if self.prev_io:
                                s["io_read_mbs"] = round((io.read_bytes - self.prev_io.read_bytes) / dt / 1048576, 2)
                                s["io_write_mbs"] = round((io.write_bytes - self.prev_io.write_bytes) / dt / 1048576, 2)
                            self.prev_io = io
                    hot = self._hot_thread(p, dt)
                    if hot is not None:
                        s["hot_thread"] = hot
                except psutil.AccessDenied:
                    self._warn_once("denied", "Acceso denegado al proceso (¿juego con anti-cheat o elevado?). "
                                              "Ejecuta GV Optimizer como administrador.")
                except psutil.NoSuchProcess:
                    pass
            if self.gpu:
                try:
                    s.update(self.gpu.sample(p.pid if p else None))
                except Exception as e:
                    self._warn_once("gpu_s", f"Error leyendo GPU: {e}")
            self.session.write("sys", **s)
            if now >= flush_at:
                self.session.flush()
                flush_at = now + 1.0
            self.stop_evt.wait(self.interval)
        if self.gpu:
            self.gpu.close()

    def _hot_thread(self, p, dt):
        """% de un núcleo que consume el hilo más cargado (normalmente el hilo principal o de render)."""
        try:
            cur = {t.id: t.user_time + t.system_time for t in p.threads()}
        except psutil.Error:
            return None
        best = 0.0
        for tid, v in cur.items():
            if tid in self.prev_threads:
                best = max(best, (v - self.prev_threads[tid]) / dt * 100)
        first = not self.prev_threads
        self.prev_threads = cur
        return None if first else round(min(best, 100.0), 1)


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


def list_processes(top=20):
    """Procesos con más CPU/RAM, útil para encontrar el nombre exacto del juego."""
    procs = list(psutil.process_iter(["name", "pid", "memory_info"]))
    for p in procs:
        _safe(lambda: p.cpu_percent(None))
    time.sleep(1.0)
    rows = []
    ncpu = psutil.cpu_count() or 1
    for p in procs:
        cpu = _safe(lambda: p.cpu_percent(None))
        if cpu is None or not p.info["memory_info"] or p.info["pid"] == 0:  # 0 = "System Idle Process"
            continue
        rows.append((cpu / ncpu, p.info["memory_info"].rss / 1048576, p.info["pid"], p.info["name"]))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return rows[:top]
