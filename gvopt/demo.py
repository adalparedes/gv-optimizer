"""Juego simulado para probar toda la cadena sin tener un juego real: genera frames,
compilaciones de shaders con tirones, cargas de animación, una fuga de memoria y errores."""
import os
import random
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdk", "python"))
import gvopt_client as gv  # noqa: E402


def _busy(sec):
    end = time.perf_counter() + sec
    x = 0
    while time.perf_counter() < end:
        x += 1


def fake_game(duration, port, stop_evt):
    gv.init(port=port)
    rnd = random.Random(7)
    gv.mark("menu_principal")
    with gv.measure("scene", "Nivel_01 (carga)"):
        _busy(0.4)
    gv.mark("inicio_nivel_01")
    leak, frame, t_end = [], 0, time.perf_counter() + duration
    heavy_from, heavy_to = duration * 0.55, duration * 0.75
    t0 = time.perf_counter()
    while time.perf_counter() < t_end and not stop_evt.is_set():
        start = time.perf_counter()
        el = start - t0
        heavy = heavy_from <= el <= heavy_to
        if heavy and frame and abs(el - heavy_from) < 0.02:
            gv.mark("zona_pesada")
        _busy(rnd.uniform(0.006, 0.009) + (0.008 if heavy else 0))
        if frame % 180 == 90:
            ms = rnd.uniform(35, 90)
            _busy(ms / 1000)
            gv.event("shader", f"Shaders/Water_PBR variante {frame // 180}", ms)
        if frame % 420 == 300:
            ms = rnd.uniform(25, 60)
            _busy(ms / 1000)
            gv.event("animation", rnd.choice(["Anim/Boss_Attack_03", "Anim/Player_Roll", "Anim/NPC_Idle_Var2"]), ms)
        if frame % 700 == 500:
            ms = rnd.uniform(90, 160)
            _busy(ms / 1000)
            gv.event("asset", "Texturas/Terreno_4k.dds (carga síncrona)", ms)
        if frame % 8 == 0:
            leak.append(bytearray(250_000))  # fuga intencional ~1.8 MB/s
        if frame % 300 == 150:
            gv.log("error", "NullReferenceException: EnemyAI.Update() línea 88")
        if frame % 200 == 20:
            gv.log("warning", "Texture streaming budget exceeded (512 MB)")
        if frame % 60 == 0:
            gv.event("ai", "Pathfinding.Recalcular", rnd.uniform(1, 4))
        spare = 1 / 60 - (time.perf_counter() - start)
        if spare > 0:
            time.sleep(spare)
        dt = (time.perf_counter() - start) * 1000
        gv.frame(dt, draw=int(rnd.gauss(3200 if heavy else 1500, 120)), setpass=int(rnd.gauss(180, 20)),
                 tris=int(rnd.gauss(1_400_000, 50_000)), gc_kb=round(rnd.uniform(0.5, 3.5), 2),
                 mem_mb=round(80 + len(leak) * 0.25, 1))
        frame += 1
    gv.mark("fin_nivel")


class _ThreadGame:
    """Imita la interfaz de Popen (pid, poll, terminate)."""

    def __init__(self, duration, port):
        self.pid = os.getpid()
        self._stop = threading.Event()
        self._th = threading.Thread(target=fake_game, args=(duration, port, self._stop), daemon=True)
        self._th.start()

    def poll(self):
        return None if self._th.is_alive() else 0

    def terminate(self):
        self._stop.set()


def start(duration, port):
    """Lanza el juego simulado en un proceso aparte (como un juego real) y devuelve el Popen."""
    import subprocess
    if getattr(sys, "frozen", False):  # dentro del .exe no hay intérprete: corre en un hilo
        return _ThreadGame(duration, port)
    return subprocess.Popen([sys.executable, os.path.abspath(__file__), str(duration), str(port)])


if __name__ == "__main__":
    fake_game(float(sys.argv[1]), int(sys.argv[2]), threading.Event())
