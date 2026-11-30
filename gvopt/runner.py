"""Motor de una sesión de monitoreo: lo usan la línea de comandos y el launcher."""
import os
import subprocess
import time

from . import hardware
from .collector import SystemCollector
from .live import LiveServer
from .presentmon import PresentMonReader, find_presentmon
from .receiver import UdpReceiver
from .report import build_report
from .session import Session


class Monitor:
    def __init__(self, out_dir, process=None, pid=None, launch_exe=None, launch_args=None,
                 udp=7777, web=7778, interval=0.5, target=None, presentmon=None,
                 use_presentmon=True, use_web=True, demo_duration=None, log=print):
        self.out_dir, self.process, self.pid = out_dir, process, pid
        self.launch_exe, self.launch_args = launch_exe, launch_args or []
        self.udp, self.web_port, self.interval, self.target = udp, web, interval, target
        self.presentmon, self.use_presentmon, self.use_web = presentmon, use_presentmon, use_web
        self.demo_duration = demo_duration
        self.log = log
        self.parts, self.game, self.web, self.session, self.collector = [], None, None, None, None

    def start(self):
        if self.launch_exe:
            # lanzamos el juego nosotros: así sabemos su nombre aunque cree procesos hijos
            self.game = subprocess.Popen([self.launch_exe, *self.launch_args],
                                         cwd=os.path.dirname(self.launch_exe) or None)
            self.process = self.process or os.path.basename(self.launch_exe)
            self.log(f"Juego lanzado: {self.launch_exe} (pid {self.game.pid})")
        elif self.demo_duration:
            from . import demo
            self.game = demo.start(self.demo_duration, self.udp)
            self.pid = self.game.pid

        try:
            hw = hardware.detect()
        except Exception as e:
            hw = {}
            self.log(f"No se pudo detectar el hardware: {e}")
        if not self.target:
            # objetivo = refresco del monitor principal (donde corre el juego)
            self.target = hardware.primary_refresh(hw) or 60
        if hw:
            self.log("Hardware: " + hardware.summary(hw))
        self.log(f"FPS objetivo: {self.target}")
        meta = {"process": self.process or ("demo" if self.demo_duration else None), "pid": self.pid,
                "target_fps": self.target, "tool": "GV Optimizer", "hw": hw}
        self.session = Session(self.out_dir, meta)

        recv = UdpReceiver(self.session, port=self.udp)  # lanza OSError si el puerto está ocupado
        recv.start()
        self.parts.append(recv)

        self.collector = SystemCollector(self.session, name=self.process, pid=self.pid, interval=self.interval)
        self.collector.start()
        self.parts.append(self.collector)

        if self.use_presentmon and (self.process or self.pid) and not self.demo_duration:
            exe = find_presentmon(self.presentmon)
            if exe:
                pm = PresentMonReader(self.session, exe, process_name=self.process,
                                      pid=None if self.process else self.pid)
                pm.start()
                self.parts.append(pm)
                self.log(f"PresentMon activo: {exe}")
            else:
                self.log("PresentMon no encontrado: FPS solo vía SDK. Ponlo en la carpeta tools/ "
                         "(https://github.com/GameTechDev/PresentMon/releases)")

        if self.use_web:
            try:
                self.web = LiveServer(self.session, self.web_port).start()
                self.log(f"Panel en vivo: {self.web.url}")
            except OSError as e:
                self.log(f"Panel web desactivado (puerto {self.web_port} ocupado): {e}")
        self.log(f"Grabando en {self.session.path}")
        return self

    def game_finished(self):
        if self.game is not None and self.game.poll() is not None and self.demo_duration:
            return True
        return self.collector is not None and self.collector.process_ended.is_set()

    def stop(self):
        """Detiene todo y devuelve (ruta_reporte, resultado_análisis)."""
        if self.demo_duration and self.game and self.game.poll() is None:
            self.game.terminate()
        for p in self.parts:
            p.stop()
        time.sleep(0.4)
        if self.web:
            self.web.stop()
        self.session.close()
        return build_report(self.session.path, self.target)
