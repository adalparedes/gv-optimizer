"""Genera un reporte HTML autocontenido (sin internet) a partir del análisis."""
import html
import json

from .analyzer import analyze, cause_label
from .i18n import get_lang, t
from .session import load_records

W, H, PL, PB = 1100, 200, 44, 18


def _t(s):
    s = int(s)
    return f"{s // 60:02d}:{s % 60:02d}"


def _down(points, n=1600, keep="max"):
    """Reduce puntos conservando los picos (importante para no esconder tirones)."""
    if len(points) <= n:
        return points
    step = len(points) / n
    out = []
    for i in range(n):
        b = points[int(i * step): int((i + 1) * step)] or [points[-1]]
        out.append(max(b, key=lambda p: p[1]) if keep == "max" else b[len(b) // 2])
    return out


def svg_chart(series, xmax, ymax, refs=(), marks=(), dots=(), unit=""):
    ymax = ymax or 1
    xmax = xmax or 1
    pw, ph = W - PL, H - PB

    def X(x):
        return PL + pw * x / xmax

    def Y(y):
        return ph - ph * min(max(y, 0) / ymax, 1)

    o = [f'<svg viewBox="0 0 {W} {H}" class="ch">']
    for i in range(5):
        y = ph - ph * i / 4
        o.append(f'<line x1="{PL}" x2="{W}" y1="{y:.1f}" y2="{y:.1f}" class="g"/>'
                 f'<text x="{PL - 6}" y="{y + 4:.1f}" class="yl">{ymax * i / 4:.0f}{unit}</text>')
    for i in range(7):
        x = xmax * i / 6
        o.append(f'<text x="{X(x):.1f}" y="{H - 3}" class="xl">{_t(x)}</text>')
    for m in marks:
        x = X(m["ts"])
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{ph}" class="mk"/>'
                 f'<text x="{x + 3:.1f}" y="11" class="mkt">{html.escape(str(m.get("name", "")))}</text>')
    for val, cls in refs:
        o.append(f'<line x1="{PL}" x2="{W}" y1="{Y(val):.1f}" y2="{Y(val):.1f}" class="{cls}"/>')
    for pts, color in series:
        pts = [p for p in pts if isinstance(p[1], (int, float))]
        if pts:
            d = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in pts)
            o.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="1.3"/>')
    for x, y, tip in dots:
        o.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3.5" class="dot"><title>{html.escape(tip)}</title></circle>')
    o.append("</svg>")
    return "".join(o)


CSS = """
:root{--bg:#0f1115;--p:#171a21;--l:#262b36;--tx:#e6e8ee;--m:#8a92a6;--ok:#3ecf8e;--warn:#f5b041;--bad:#ef5350;--a:#5aa9ff;--b:#c58bff}
*{box-sizing:border-box}body{margin:0 auto;max-width:1180px;padding:24px;background:var(--bg);color:var(--tx);font:14px/1.5 system-ui,Segoe UI,sans-serif}
h1{margin:0 0 4px;font-size:22px}h2{font-size:15px;margin:28px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--l)}
.sub{color:var(--m)}.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:16px}
.card{background:var(--p);border:1px solid var(--l);border-radius:8px;padding:10px 12px}.card b{display:block;font-size:22px;font-variant-numeric:tabular-nums}
.card small{color:var(--m)}.f{background:var(--p);border:1px solid var(--l);border-left:4px solid var(--m);border-radius:6px;padding:10px 14px;margin:8px 0}
.f.bad{border-left-color:var(--bad)}.f.warn{border-left-color:var(--warn)}.f.ok{border-left-color:var(--ok)}
.f h3{margin:0;font-size:14px}.f p{margin:4px 0 0;color:var(--m)}.f .tip{color:var(--tx)}.f .tip:before{content:"→ ";color:var(--a)}
.sev{font-size:11px;font-weight:700;text-transform:uppercase;margin-right:6px}.bad .sev{color:var(--bad)}.warn .sev{color:var(--warn)}.info .sev{color:var(--a)}.ok .sev{color:var(--ok)}
.ch{width:100%;height:auto;background:var(--p);border:1px solid var(--l);border-radius:8px}
.g{stroke:var(--l)}.yl{fill:var(--m);font-size:10px;text-anchor:end}.xl{fill:var(--m);font-size:10px;text-anchor:middle}
.mk{stroke:var(--b);stroke-dasharray:3 3;opacity:.6}.mkt{fill:var(--b);font-size:10px}.r60{stroke:var(--ok);stroke-dasharray:5 4}.r30{stroke:var(--warn);stroke-dasharray:5 4}
.dot{fill:var(--bad)}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--l);vertical-align:top}
th{color:var(--m);font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}.lg i{display:inline-block;width:12px;height:3px;margin:0 4px 3px 12px;vertical-align:middle}
code{font:12px ui-monospace,Consolas,monospace;color:var(--m)}
"""


def render(res):
    e = html.escape
    fps, s = res["fps"], res["sys"]
    meta = res["meta"]
    dur = res["duration"] or 1
    proc = e(str(meta.get("process") or t("rep.session")))
    o = [f'<!doctype html><html lang="{get_lang()}"><head><meta charset="utf-8"><title>'
         f'{t("rep.doc_title", proc=proc)}</title><style>{CSS}</style></head><body>']
    o.append(f'<h1>{t("rep.title", proc=proc)}</h1><div class="sub">'
             + e(t("rep.sub", started=meta.get("started", ""), dur=_t(dur),
                   src=res["frame_source"] or t("rep.none"), target=res["target_fps"])) + '</div>')
    if meta.get("hw"):
        from .hardware import summary
        o.append(f'<div class="sub">{e(t("rep.hw", hw=summary(meta["hw"])))}</div>')

    def card(label, val, unit=""):
        v = "—" if val is None else (f"{val:,.1f}" if isinstance(val, float) else f"{val:,}")
        return f'<div class="card"><small>{label}</small><b>{v}{unit}</b></div>'

    o.append('<div class="cards">')
    o += [card(t("rep.c.fps"), fps.get("fps_avg")), card(t("rep.c.low1"), fps.get("low1")),
          card(t("rep.c.low01"), fps.get("low01")),
          card(t("rep.c.p99"), fps.get("p99"), " ms"), card(t("rep.c.worst"), fps.get("max"), " ms"),
          card(t("rep.c.hpm"), res["hitches_per_min"]), card(t("rep.c.cpu"), s["cpu_proc"]["avg"], "%"),
          card(t("rep.c.hot"), s["hot_thread"]["avg"], "%"),
          card(t("rep.c.gpu"), s["gpu_proc"]["avg"] if s["gpu_proc"]["avg"] is not None else s["gpu"]["avg"], "%"),
          card(t("rep.c.ram"), s["private_mb"]["max"], " MB"), card(t("rep.c.vram"), s["vram_mb"]["max"], " MB"),
          card(t("rep.c.err"), res["logs"]["levels"].get("error", 0) + res["logs"]["levels"].get("exception", 0))]
    o.append("</div>")

    o.append(f"<h2>{t('rep.findings')}</h2>")
    lab = {k: t("sev." + k) for k in ("bad", "warn", "info", "ok")}
    for f in res["findings"]:
        o.append(f'<div class="f {f["sev"]}"><h3><span class="sev">{lab[f["sev"]]}</span>{e(f["title"])}</h3>'
                 + (f'<p>{e(f["detail"])}</p>' if f["detail"] else "")
                 + (f'<p class="tip">{e(f["tip"])}</p>' if f["tip"] else "") + "</div>")

    try:
        from .advisor import diagnose_result
        d = diagnose_result(res)
    except Exception:
        d = None
    if d and d["cases"]:
        o.append(f"<h2>{t('rep.cases')}</h2>")
        for c in d["cases"][:4]:
            src = " · ".join(f'<a href="{e(f["url"])}" target="_blank" rel="noopener">{e(f["titulo"])}</a>'
                             for f in c["fuentes"][:3])
            o.append(f'<div class="f info"><h3><span class="sev">{e(t("data." + c["datos"]))}</span>'
                     f'{e(c["juego"])} ({c["año"]})</h3>'
                     f'<p><b>{t("rep.cause")}</b> {e(c["causa"])}</p><p><b>{t("rep.fix")}</b> {e(c["solucion"])}</p>'
                     f'<p><b>{t("rep.ba")}</b> {e(c["antes_despues"])}</p>'
                     f'<p class="tip">{e(c["lecciones"])}</p><p class="sub">{t("rep.sources")} {src}</p></div>')
        if t("kb.body_lang_note"):
            o.append(f'<p class="sub">{e(t("kb.body_lang_note"))}</p>')

    marks = [m for m in res["marks"] if m.get("name") not in ("sdk_conectado",)][:30]
    if res["series_ft"]:
        ft = _down(res["series_ft"])
        ymax = max(40, min(fps["max"] * 1.05, fps["p99"] * 3 if fps["p99"] else 100))
        dots = [(h["ts"], min(h["dt"], ymax), f'{_t(h["ts"])} · {h["dt"]:.1f} ms · ' + "; ".join(h["near"]))
                for h in res["hitches"][:300]]
        o.append(f'<h2>{t("rep.ft")} <span class="lg"><i style="background:#3ecf8e"></i>60 FPS'
                 '<i style="background:#f5b041"></i>30 FPS<i style="background:#ef5350;height:7px;border-radius:4px">'
                 f'</i>{t("rep.hitch_legend")}</span></h2>')
        o.append(svg_chart([(ft, "#5aa9ff")], dur, ymax, refs=((16.67, "r60"), (33.33, "r30")), marks=marks, dots=dots))
        fpsr = res["series_fps"]
        o.append(f"<h2>{t('rep.fps_s')}</h2>")
        o.append(svg_chart([(fpsr, "#3ecf8e")], dur, max([v for _, v in fpsr] + [res["target_fps"]]) * 1.1,
                           marks=marks))
    sysr = res["series_sys"]
    if sysr:
        def ser(k, alt=None):
            return [(r["ts"], r.get(k) if r.get(k) is not None else r.get(alt)) for r in sysr]
        o.append(f'<h2>{t("rep.cpu_gpu")} <span class="lg"><i style="background:#5aa9ff"></i>{t("rep.cpu_proc")}'
                 f'<i style="background:#f5b041"></i>{t("rep.hot")}<i style="background:#3ecf8e"></i>GPU</span></h2>')
        o.append(svg_chart([(ser("cpu_proc", "cpu"), "#5aa9ff"), (ser("hot_thread"), "#f5b041"),
                            (ser("gpu_proc", "gpu"), "#3ecf8e")], dur, 100, marks=marks))
        mm = max([r.get("private_mb") or 0 for r in sysr] + [r.get("vram_mb") or 0 for r in sysr] + [100]) * 1.1
        o.append(f'<h2>{t("rep.mem")} <span class="lg"><i style="background:#c58bff"></i>{t("rep.ram_priv")}'
                 '<i style="background:#3ecf8e"></i>VRAM</span></h2>')
        o.append(svg_chart([(ser("private_mb"), "#c58bff"), (ser("vram_mb"), "#3ecf8e")], dur, mm, marks=marks))

    if res["hitches"]:
        o.append(f'<h2>{t("rep.worst", n=len(res["hitches"]))}</h2>')
        if res["hitch_causes"]:
            o.append(f"<p class='sub'>{t('rep.causes')}"
                     + ", ".join(f"<b>{e(cause_label(c))}</b> {n}" for c, n in res["hitch_causes"]) + "</p>")
        o.append(f"<table><tr><th>{t('rep.t.time')}</th><th>{t('rep.t.frame')}</th><th>{t('rep.t.median')}</th>"
                 f"<th>{t('rep.t.near')}</th></tr>")
        for h in res["hitches"][:25]:
            o.append(f'<tr><td>{_t(h["ts"])}</td><td class="n">{h["dt"]:.1f} ms</td><td class="n">{h["median"]} ms</td>'
                     f'<td>{e("; ".join(h["near"])) or "<span class=sub>—</span>"}</td></tr>')
        o.append("</table>")

    if res["events"]:
        o.append(f"<h2>{t('rep.events')}</h2><table><tr><th>{t('rep.t.cat')}</th><th>{t('rep.t.n')}</th>"
                 f"<th>{t('rep.t.total')}</th><th>{t('rep.t.avg')}</th><th>{t('rep.t.max')}</th>"
                 f"<th>{t('rep.t.slowest')}</th></tr>")
        for ev in res["events"]:
            top = "<br>".join(f"{e(str(n))} <code>{ms} ms @ {_t(ts)}</code>" for n, ms, ts in ev["top"][:5])
            o.append(f'<tr><td><b>{e(ev["cat"])}</b></td><td class="n">{ev["count"]}</td><td class="n">{ev["total_ms"]} ms</td>'
                     f'<td class="n">{ev["avg_ms"]} ms</td><td class="n">{ev["max_ms"]} ms</td><td>{top}</td></tr>')
        o.append("</table>")

    if res["engine"]:
        o.append(f"<h2>{t('rep.engine')}</h2><table><tr><th>{t('rep.t.metric')}</th><th>{t('rep.t.avg')}</th>"
                 f"<th>{t('rep.t.p95')}</th><th>{t('rep.t.max')}</th></tr>")
        for k, v in sorted(res["engine"].items()):
            o.append(f'<tr><td>{e(k)}</td><td class="n">{v["avg"]}</td><td class="n">{v["p95"]}</td><td class="n">{v["max"]}</td></tr>')
        o.append("</table>")

    if res["trends"]:
        o.append(f"<h2>{t('rep.trends')}</h2><table><tr><th>{t('rep.t.metric')}</th><th>{t('rep.t.start')}</th>"
                 f"<th>{t('rep.t.end')}</th><th>{t('rep.t.permin')}</th><th>{t('rep.t.r2')}</th></tr>")
        for k, tr in res["trends"].items():
            o.append(f'<tr><td>{e(k)}</td><td class="n">{tr["start"]}</td><td class="n">{tr["end"]}</td>'
                     f'<td class="n">{tr["per_min"]:+}</td><td class="n">{tr["r2"]}</td></tr>')
        o.append("</table>")

    if res["logs"]["top"]:
        o.append(f"<h2>{t('rep.logs')}</h2><table><tr><th>{t('rep.t.level')}</th><th>{t('rep.t.times')}</th>"
                 f"<th>{t('rep.t.first')}</th><th>{t('rep.t.msg')}</th></tr>")
        for lvl, msg, n, ts in res["logs"]["top"]:
            o.append(f'<tr><td class="{ "bad" if lvl in ("error", "exception") else "warn"}">{e(lvl)}</td>'
                     f'<td class="n">{n}</td><td>{_t(ts)}</td><td><code>{e(msg)}</code></td></tr>')
        o.append("</table>")

    pm = res.get("present_mode")
    pg = res.get("present_gpu")
    if pm or pg:
        o.append(f"<h2>{t('rep.present')}</h2><p class='sub'>")
        if pm:
            o.append(t("rep.pm_line", api=e(pm.get("runtime", "")), mode=e(pm.get("present_mode", "")),
                       sync=e(str(pm.get("sync_interval", ""))), tear=e(str(pm.get("tearing", "")))) + "<br>")
        if pg:
            o.append(e(t("rep.pg_line", gpu=pg["gpu_ms_avg"], cpu=pg["cpu_ms_avg"], lat=pg["latency_avg"])))
        o.append("</p>")

    nfr = f"{fps.get('frames', 0):,}"
    o.append(f'<p class="sub" style="margin-top:30px">{e(t("rep.footer", n=nfr))}</p>')
    o.append("</body></html>")
    return "".join(o)


def build_report(jsonl_path, target_fps=None):
    recs = load_records(jsonl_path)
    meta = next((r for r in recs if r["type"] == "meta"), {})
    if not meta.get("hw"):
        # sesión antigua sin datos de hardware: usamos el equipo actual
        try:
            from .hardware import detect
            meta["hw"] = detect()
            meta["hw_detected_later"] = True
        except Exception:
            pass
    if not target_fps:
        target_fps = meta.get("target_fps") or 60
    res = analyze(recs, target_fps)
    out = jsonl_path.rsplit(".", 1)[0] + ".html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(res))
    summary = {k: res[k] for k in ("duration", "frame_source", "fps", "hitches_per_min", "findings")}
    with open(jsonl_path.rsplit(".", 1)[0] + ".summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return out, res
