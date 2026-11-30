"""Detecta el hardware del equipo para que el análisis use valores reales
(refresco del monitor principal, VRAM, RAM, CPU) en vez de suposiciones."""
import ctypes
import json
import re
import subprocess
from ctypes import wintypes

import psutil


class _DEVMODE(ctypes.Structure):
    _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
                ("dmFields", wintypes.DWORD), ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
                ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32),
                ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                ("dmDisplayFrequency", wintypes.DWORD)]


class _DISPLAY_DEVICE(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32), ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD), ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]


def displays():
    """Monitores activos: resolución y Hz actuales, Hz máximo a esa resolución y cuál es el principal."""
    out = []
    try:
        u = ctypes.windll.user32
    except AttributeError:
        return out
    i = 0
    while True:
        dd = _DISPLAY_DEVICE()
        dd.cb = ctypes.sizeof(dd)
        if not u.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
            break
        i += 1
        if not dd.StateFlags & 1:  # no conectado al escritorio
            continue
        cur = _DEVMODE()
        cur.dmSize = ctypes.sizeof(cur)
        u.EnumDisplaySettingsW(dd.DeviceName, -1, ctypes.byref(cur))
        best, j = 0, 0
        while True:
            m = _DEVMODE()
            m.dmSize = ctypes.sizeof(m)
            if not u.EnumDisplaySettingsW(dd.DeviceName, j, ctypes.byref(m)):
                break
            j += 1
            if (m.dmPelsWidth, m.dmPelsHeight) == (cur.dmPelsWidth, cur.dmPelsHeight):
                best = max(best, m.dmDisplayFrequency)
        out.append({"name": dd.DeviceName, "primary": bool(dd.StateFlags & 4),
                    "res": f"{cur.dmPelsWidth}x{cur.dmPelsHeight}", "hz": cur.dmDisplayFrequency, "max_hz": best})
    out.sort(key=lambda d: not d["primary"])
    return out


def xmp_speed(part):
    """Velocidad nominal (XMP) leída del número de pieza: Kingston KF3600C18..., Corsair ...3200C16,
    G.Skill F4-3600C16... Windows solo informa la velocidad JEDEC."""
    m = re.search(r"(\d{4})C\d{2}", part or "")
    if m and 1600 <= int(m.group(1)) <= 8800:
        return int(m.group(1))
    return None


def _ps_json(cmd):
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd + " | ConvertTo-Json -Compress"],
                           capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(r.stdout) if r.stdout.strip() else []
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def detect():
    hw = {"cpu_threads": psutil.cpu_count(), "cpu_cores": psutil.cpu_count(logical=False),
          "ram_gb": round(psutil.virtual_memory().total / 1024 ** 3, 1), "displays": displays()}
    cpu = _ps_json("Get-CimInstance Win32_Processor | Select-Object Name")
    if cpu:
        hw["cpu"] = (cpu[0].get("Name") or "").strip()
    gpus = _ps_json("Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion")
    hw["gpus"] = [{"name": g.get("Name"), "driver": g.get("DriverVersion")} for g in gpus]
    mem = _ps_json("Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,Speed,ConfiguredClockSpeed,PartNumber")
    hw["ram_modules"] = [{"gb": round(int(m.get("Capacity") or 0) / 1024 ** 3),
                          "rated": m.get("Speed"), "configured": m.get("ConfiguredClockSpeed"),
                          "part": (m.get("PartNumber") or "").strip(),
                          "xmp": xmp_speed(m.get("PartNumber"))} for m in mem]
    try:
        from .pdh import VRAM_CAPACITY_MB
        hw["vram_mb"] = VRAM_CAPACITY_MB
    except Exception:
        pass
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers")
        hw["hags"] = winreg.QueryValueEx(k, "HwSchMode")[0] == 2  # 2 = activado, 1 = desactivado
    except OSError:
        hw["hags"] = None
    return hw


def primary_refresh(hw=None):
    d = (hw or {}).get("displays") if hw else displays()
    return d[0]["hz"] if d else 60


def summary(hw):
    """Una línea legible para cabeceras de reporte."""
    parts = []
    if hw.get("cpu"):
        parts.append(f"{hw['cpu']} ({hw.get('cpu_cores')}C/{hw.get('cpu_threads')}T)")
    for g in hw.get("gpus", []):
        parts.append(f"{g['name']}" + (f" {hw['vram_mb'] / 1024:.0f} GB" if hw.get("vram_mb") else ""))
    mods = hw.get("ram_modules") or []
    spd = min((m["configured"] for m in mods if m.get("configured")), default=None)
    parts.append(f"{hw.get('ram_gb')} GB RAM" + (f" @ {spd} MT/s" if spd else ""))
    for d in hw.get("displays", []):
        try:
            from .i18n import t
            lbl = t("hw.monitor_primary") if d["primary"] else t("hw.monitor")
        except Exception:
            lbl = "monitor principal" if d["primary"] else "monitor"
        parts.append(f"{lbl} {d['res']} @ {d['hz']} Hz")
    return " · ".join(parts)
