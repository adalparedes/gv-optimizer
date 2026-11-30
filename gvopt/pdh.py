"""Lectura de contadores de GPU de Windows (los mismos que usa el Administrador
de tareas) vía PDH con ctypes. Funciona con GPUs AMD, NVIDIA e Intel."""
import ctypes
import re
from collections import defaultdict
from ctypes import wintypes

PDH_FMT_DOUBLE = 0x00000200
PDH_FMT_NOCAP100 = 0x00008000
PDH_MORE_DATA = 0x800007D2

_pdh = ctypes.WinDLL("pdh")
_pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
_pdh.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_void_p)]
_pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
_pdh.PdhGetFormattedCounterArrayW.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                              ctypes.POINTER(wintypes.DWORD),
                                              ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_pdh.PdhCloseQuery.argtypes = [ctypes.c_void_p]
for _fn in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData",
            "PdhGetFormattedCounterArrayW", "PdhCloseQuery"):
    getattr(_pdh, _fn).restype = ctypes.c_long


class _Value(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]


class _Item(ctypes.Structure):
    _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", _Value)]


def _vram_capacity_mb():
    """Capacidad de VRAM de la GPU más grande, leída del registro del driver."""
    import winreg
    best = 0
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                              r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}")
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                v, _ = winreg.QueryValueEx(winreg.OpenKey(root, sub), "HardwareInformation.qwMemorySize")
                best = max(best, int(v))
            except (OSError, ValueError, TypeError):
                pass
    except OSError:
        pass
    return round(best / 1048576) if best else None


VRAM_CAPACITY_MB = _vram_capacity_mb()

_ENG_RE =re.compile(r"pid_(\d+)_(luid_.*?_phys_\d+_eng_\d+)_engtype_(.*)$")
_PID_RE = re.compile(r"pid_(\d+)_")


class GpuCounters:
    def __init__(self):
        self.q = ctypes.c_void_p()
        if _pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)) != 0:
            raise OSError("PdhOpenQuery falló")
        self.c_eng = self._add(r"\GPU Engine(*)\Utilization Percentage")
        self.c_pmem = self._add(r"\GPU Process Memory(*)\Dedicated Usage")
        self.c_amem = self._add(r"\GPU Adapter Memory(*)\Dedicated Usage")
        _pdh.PdhCollectQueryData(self.q)

    def _add(self, path):
        h = ctypes.c_void_p()
        if _pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(h)) != 0:
            raise OSError(f"Contador no disponible: {path}")
        return h

    def _array(self, counter):
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        fmt = PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
        st = _pdh.PdhGetFormattedCounterArrayW(counter, fmt, ctypes.byref(size), ctypes.byref(count), None)
        if (st & 0xFFFFFFFF) != PDH_MORE_DATA or size.value == 0:
            return []
        buf = (ctypes.c_byte * size.value)()
        if _pdh.PdhGetFormattedCounterArrayW(counter, fmt, ctypes.byref(size), ctypes.byref(count), buf) != 0:
            return []
        items = ctypes.cast(buf, ctypes.POINTER(_Item))
        return [(items[i].szName, items[i].FmtValue.doubleValue)
                for i in range(count.value) if items[i].FmtValue.CStatus <= 1]

    def sample(self, pid=None):
        """Devuelve dict con gpu total %, gpu del proceso %, vram del proceso y total (MB)."""
        _pdh.PdhCollectQueryData(self.q)
        engines, proc_eng = defaultdict(float), defaultdict(float)
        for name, val in self._array(self.c_eng):
            m = _ENG_RE.match(name)
            if not m:
                continue
            key = m.group(2) + m.group(3)
            engines[key] += val
            if pid is not None and int(m.group(1)) == pid:
                proc_eng[key] += val
        out = {"gpu": round(min(max(engines.values(), default=0.0), 100.0), 1)}
        if pid is not None:
            out["gpu_proc"] = round(min(max(proc_eng.values(), default=0.0), 100.0), 1)
            vram = sum(v for n, v in self._array(self.c_pmem)
                       if (m := _PID_RE.match(n)) and int(m.group(1)) == pid)
            out["vram_mb"] = round(vram / 1048576, 1)
        amem = [v for _, v in self._array(self.c_amem)]
        out["vram_used_mb"] = round(max(amem, default=0.0) / 1048576, 1)
        if VRAM_CAPACITY_MB:
            out["vram_total_mb"] = VRAM_CAPACITY_MB
        return out

    def per_process(self):
        """{pid: gpu%} de todos los procesos (útil para encontrar cuál es el juego)."""
        _pdh.PdhCollectQueryData(self.q)
        eng = defaultdict(float)
        for name, val in self._array(self.c_eng):
            m = _ENG_RE.match(name)
            if m:
                eng[(int(m.group(1)), m.group(2) + m.group(3))] += val
        out = defaultdict(float)
        for (pid, _), v in eng.items():
            out[pid] = max(out[pid], v)
        return out

    def close(self):
        _pdh.PdhCloseQuery(self.q)
