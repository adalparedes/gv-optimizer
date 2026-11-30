"""Cliente GV Optimizer para juegos en Python (pygame, arcade, panda3d, etc.).

    import gvopt_client as gv
    gv.init()
    while running:
        ...
        gv.frame(dt_ms, draw=draw_calls)
    with gv.measure("asset", "nivel1.png"):
        img = pygame.image.load("nivel1.png")
"""
import json
import socket
import time
from contextlib import contextmanager

_sock = None
_addr = ("127.0.0.1", 7777)


def init(host="127.0.0.1", port=7777):
    global _sock, _addr
    _addr = (host, port)
    _sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def send(t, **data):
    if _sock is None:
        init()
    try:
        _sock.sendto(json.dumps({"t": t, **data}).encode("utf-8"), _addr)
    except OSError:
        pass  # el logger no está escuchando: el juego nunca debe fallar por esto


def frame(dt_ms, **extras):
    send("frame", dt=round(dt_ms, 3), **extras)


def event(cat, name, ms=None, **extras):
    send("event", cat=cat, name=name, ms=None if ms is None else round(ms, 3), **extras)


def log(level, msg, **extras):
    send("log", level=level, msg=str(msg), **extras)


def mark(name, **extras):
    send("mark", name=name, **extras)


@contextmanager
def measure(cat, name):
    t = time.perf_counter()
    try:
        yield
    finally:
        event(cat, name, (time.perf_counter() - t) * 1000)
