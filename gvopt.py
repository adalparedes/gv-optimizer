"""GV Optimizer — logger/debugger de rendimiento para videojuegos.

  py gvopt.py procs                                 lista procesos para encontrar el nombre del juego
  py gvopt.py monitor --process MiJuego.exe         graba sesión (Ctrl+C para terminar)
  py gvopt.py monitor                               solo SDK (el juego envía sus datos por UDP)
  py gvopt.py report sessions/archivo.jsonl         vuelve a generar el reporte HTML
  py gvopt.py demo                                  prueba con un juego simulado
"""
import argparse
import os
import sys
import time
import webbrowser

from gvopt.collector import find_process, list_processes
from gvopt.live import live_payload
from gvopt.report import build_report
from gvopt.runner import Monitor

ROOT = os.path.dirname(os.path.abspath(__file__))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _fmt(v, d=0):
    return "—" if v is None else f"{v:.{d}f}"


def run_session(args, demo=False):
    mon = Monitor(args.out, process=args.process, pid=args.pid, udp=args.udp, web=args.web,
                  interval=args.interval, target=args.target, presentmon=getattr(args, "presentmon", None),
                  use_presentmon=not args.no_presentmon, use_web=not args.no_web,
                  demo_duration=args.duration if demo else None)
    try:
        mon.start()
    except OSError as e:
        print(f"No se pudo iniciar (¿puerto UDP {args.udp} ocupado?): {e}")
        return
    if mon.web and not args.no_browser:
        webbrowser.open(mon.web.url)
    if args.process and not find_process(args.process, args.pid):
        print(f"Esperando a que arranque {args.process}...")
    print("Ctrl+C para terminar y generar el reporte.\n")
    t_end = time.time() + args.duration if args.duration and not demo else None
    try:
        while True:
            time.sleep(1)
            p = live_payload(mon.session)
            s = p["sys"][-1] if p["sys"] else {}
            c = p["counts"]
            line = (f"\r[{int(p['now']) // 60:02d}:{int(p['now']) % 60:02d}] FPS {_fmt(p['fps'], 1)} | "
                    f"1%low {_fmt(p['low1'], 1)} | CPU {_fmt(s.get('cpu_proc', s.get('cpu')))}% "
                    f"hilo {_fmt(s.get('hot_thread'))}% | GPU {_fmt(s.get('gpu_proc', s.get('gpu')))}% | "
                    f"RAM {_fmt(s.get('private_mb'))}MB | ev {c.get('event', 0)} | "
                    f"err {c.get('log_error', 0)}   ")
            print(line, end="", flush=True)
            if t_end and time.time() >= t_end:
                break
            if demo and mon.game_finished():
                break
            if args.stop_on_exit and mon.game_finished():
                print("\nEl juego se cerró.")
                break
    except KeyboardInterrupt:
        pass
    print("\nDeteniendo...")
    out, res = mon.stop()
    print(f"\nReporte: {out}")
    _print_summary(res)
    if not args.no_browser:
        webbrowser.open("file:///" + os.path.abspath(out).replace("\\", "/"))


def _print_summary(res):
    f = res["fps"]
    if f:
        print(f"FPS medio {f['fps_avg']} | 1% low {f['low1']} | 0.1% low {f['low01']} | "
              f"peor frame {f['max']} ms | tirones {len(res['hitches'])}")
    icons = {"bad": "[!!]", "warn": "[! ]", "info": "[i ]", "ok": "[ok]"}
    for x in res["findings"]:
        print(f"  {icons[x['sev']]} {x['title']}")


def main():
    ap = argparse.ArgumentParser(description="GV Optimizer — logger de rendimiento para videojuegos")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--out", default=os.path.join(ROOT, "sessions"), help="carpeta de sesiones")
        p.add_argument("--udp", type=int, default=7777, help="puerto UDP del SDK")
        p.add_argument("--web", type=int, default=7778, help="puerto del panel en vivo")
        p.add_argument("--no-web", action="store_true")
        p.add_argument("--no-browser", action="store_true", help="no abrir el navegador")
        p.add_argument("--interval", type=float, default=0.5, help="segundos entre muestras de CPU/GPU/RAM")
        p.add_argument("--target", type=int, default=None, help="FPS objetivo (por defecto: Hz del monitor principal)")
        p.add_argument("--duration", type=float, default=0, help="segundos a grabar (0 = hasta Ctrl+C)")

    m = sub.add_parser("monitor", help="graba una sesión")
    common(m)
    m.add_argument("--process", "-p", help="nombre del ejecutable, ej. MiJuego.exe")
    m.add_argument("--pid", type=int)
    m.add_argument("--presentmon", help="ruta a PresentMon.exe")
    m.add_argument("--no-presentmon", action="store_true")
    m.add_argument("--stop-on-exit", action="store_true", help="terminar cuando se cierre el juego")

    d = sub.add_parser("demo", help="prueba con un juego simulado")
    common(d)
    d.set_defaults(process=None, pid=None, duration=40, stop_on_exit=False, no_presentmon=True)

    r = sub.add_parser("report", help="genera el reporte HTML de una sesión")
    r.add_argument("file")
    r.add_argument("--target", type=int, default=None)

    sub.add_parser("procs", help="lista procesos activos (CPU/RAM)")

    a = ap.parse_args()
    if a.cmd == "procs":
        print(f"{'CPU%':>6} {'RAM MB':>9} {'PID':>7}  NOMBRE")
        for cpu, ram, pid, name in list_processes():
            print(f"{cpu:6.1f} {ram:9.0f} {pid:7d}  {name}")
    elif a.cmd == "report":
        out, res = build_report(a.file, a.target)
        print(f"Reporte: {out}")
        _print_summary(res)
    elif a.cmd == "demo":
        run_session(a, demo=True)
    else:
        run_session(a)


if __name__ == "__main__":
    main()
