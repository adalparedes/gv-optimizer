"""Receptor UDP de eventos enviados por el SDK dentro del juego.

Protocolo: cada datagrama contiene uno o más objetos JSON separados por salto de línea.
  {"t":"frame","dt":16.6,"draw":1200,"tris":850000,"gc_kb":2.1}   -> 1 por frame
  {"t":"event","cat":"shader","name":"Water_PBR","ms":45.2}        -> operación medida
  {"t":"log","level":"error","msg":"NullReference en Enemy.Update"}
  {"t":"mark","name":"nivel_2"}                                   -> marcador en la línea de tiempo
Categorías sugeridas de event: shader, animation, asset, load, scene, physics, ai, audio, gc, network, custom.
"""
import json
import socket
import threading

ALLOWED = {"frame", "event", "log", "mark", "stat"}


class UdpReceiver(threading.Thread):
    def __init__(self, session, host="127.0.0.1", port=7777):
        super().__init__(daemon=True)
        self.session = session
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        self.sock.bind((host, port))
        self.sock.settimeout(0.3)
        self.stop_evt = threading.Event()
        self.bad = 0
        self.clients = set()

    def stop(self):
        self.stop_evt.set()

    def run(self):
        while not self.stop_evt.is_set():
            try:
                data, addr = self.sock.recvfrom(65535)
            except (socket.timeout, ConnectionResetError):
                continue
            except OSError:
                break
            if addr not in self.clients:
                self.clients.add(addr)
                self.session.write("mark", name="sdk_conectado", addr=f"{addr[0]}:{addr[1]}", src="gvopt")
            for line in data.decode("utf-8", "replace").splitlines():
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                    if not isinstance(msg, dict):
                        raise ValueError
                except ValueError:
                    self.bad += 1
                    continue
                t = msg.pop("t", "event")
                msg.pop("ts", None)
                msg.pop("type", None)
                if t not in ALLOWED:
                    msg["orig_type"] = t
                    t = "event"
                self.session.write(t, **msg)
        self.sock.close()
