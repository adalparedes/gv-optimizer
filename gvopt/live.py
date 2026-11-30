"""Panel en vivo en el navegador (http://127.0.0.1:7778). Solo librería estándar.

Pestañas: En vivo (métricas y gráficos), Diagnóstico (módulo de casos), Casos (biblioteca)
y Reportes (reporte parcial, CSV y sesiones anteriores)."""
import csv
import io
import json
import os
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from .stats import fps_stats, pct


def main_swapchain(presents):
    """Swap chain con más frames = la ventana principal del juego (ignora overlays y launchers)."""
    c = Counter(p.get("sc") for p in presents)
    return c.most_common(1)[0][0] if c else None


def primary_frames(frames):
    pres = [f for f in frames if f["type"] == "present"]
    if len(pres) >= 10:
        sc = main_swapchain(pres[-2000:])
        return [f for f in pres if f.get("sc") == sc]
    return [f for f in frames if f["type"] == "frame"]


def _session_stats(session, sc):
    """Estadísticas de toda la sesión (cacheadas 2 s: ordenar una hora de frames cuesta)."""
    c = getattr(session, "_gv_stats", None)
    if c and time.time() - c[0] < 2 and c[1] == sc:
        return c[2]
    dts = session.session_dts(sc) if hasattr(session, "session_dts") else []
    st = _extended(dts)
    session._gv_stats = (time.time(), sc, st)
    return st


def _extended(dts):
    """fps_stats + tartamudeo y varianza frame a frame (como CapFrameX)."""
    st = fps_stats(dts)
    if not st:
        return st
    med = st["p50"]
    total = sum(dts)
    stut = sum(d for d in dts if d > med * 2.5)
    st["stutter_pct"] = round(100 * stut / total, 2) if total else 0
    st["stutter_n"] = sum(1 for d in dts if d > med * 2.5)
    var = [0, 0, 0, 0]
    for a, b in zip(dts, dts[1:]):
        x = abs(b - a)
        var[0 if x < 2 else 1 if x < 4 else 2 if x < 8 else 3] += 1
    n = max(1, len(dts) - 1)
    st["variance"] = [round(100 * v / n, 1) for v in var]
    return st


def _hist(dts, target_ms):
    if not dts:
        return {"bins": [], "w": 1}
    hi = max(target_ms * 3, pct(sorted(dts), 99.5) or 0)
    w = max(0.5, round(hi / 40, 1))
    bins = [0] * (int(hi / w) + 1)
    for d in dts:
        bins[min(len(bins) - 1, int(d / w))] += 1
    return {"bins": bins, "w": w}


def _compress(frames, limit=6000):
    """Si hay demasiados frames, agrupa conservando el peor frametime de cada grupo (los picos)."""
    rows = [[f["ts"], f["dt"], f.get("gpu_ms"), f.get("cpu_ms")] for f in frames]
    if len(rows) <= limit:
        return rows
    k = len(rows) / limit
    out = []
    for i in range(limit):
        g = rows[int(i * k):int((i + 1) * k)]
        if g:
            out.append(max(g, key=lambda r: r[1]))
    return out


def live_payload(session, win=30):
    snap = session.snapshot()
    now = session.now()
    meta = session.meta
    target = meta.get("target_fps") or 60
    target_ms = 1000 / target
    frames = primary_frames(snap["frames"])
    sc = frames[-1].get("sc", frames[-1]["type"]) if frames else None
    wf = [f for f in frames if now - f["ts"] <= win and f.get("dt")]
    wdt = [f["dt"] for f in wf]
    last10 = [f["dt"] for f in frames if now - f["ts"] <= 10 and f.get("dt")]
    last2 = [f for f in frames if now - f["ts"] <= 2 and f.get("dt")]
    st10, st2 = fps_stats(last10), fps_stats([f["dt"] for f in last2])

    # cuello de botella (PresentMon: MsGPUBusy / MsCPUBusy frente al frametime)
    bott = None
    bf = [f for f in frames if now - f["ts"] <= 3 and f.get("gpu_ms") is not None and f.get("dt")]
    if bf:
        g = sum(1 for f in bf if f["gpu_ms"] >= f["dt"] * 0.9)
        c = sum(1 for f in bf if f.get("cpu_ms") is not None and f["cpu_ms"] >= f["dt"] * 0.9 and f["gpu_ms"] < f["dt"] * 0.9)
        lat = [f["latency_ms"] for f in bf if f.get("latency_ms")]
        bott = {"gpu": round(100 * g / len(bf)), "cpu": round(100 * c / len(bf)),
                "gpu_ms": round(sum(f["gpu_ms"] for f in bf) / len(bf), 2),
                "cpu_ms": round(sum(f.get("cpu_ms") or 0 for f in bf) / len(bf), 2),
                "ft_ms": round(sum(f["dt"] for f in bf) / len(bf), 2),
                "latency": round(sum(lat) / len(lat), 1) if lat else None}

    # FPS por segundo y tirones dentro de la ventana
    fps_s = Counter(int(f["ts"]) for f in wf)
    med = pct(sorted(wdt), 50) or target_ms
    hitches = [[f["ts"], f["dt"]] for f in wf if f["dt"] > max(med * 2.5, target_ms * 2)]

    # modo de presentación (Flip/Composed...) del swap chain principal
    pm = getattr(session, "_gv_pmodes", {})
    for e in snap["events"]:
        if e.get("name") == "present_mode":
            pm[e.get("sc")] = e
    session._gv_pmodes = pm
    pmode = pm.get(sc)

    extras = {}
    sdk = [f for f in snap["frames"] if f["type"] == "frame"]
    if sdk:
        extras = {k: v for k, v in sdk[-1].items() if k not in ("ts", "type", "dt") and isinstance(v, (int, float))}
    if "hw_line" not in meta and meta.get("hw"):
        try:
            from .hardware import summary
            meta["hw_line"] = summary(meta["hw"])
        except Exception:
            meta["hw_line"] = ""
    return {
        "now": now, "win": win, "meta": meta, "target": target,
        "fps": st2.get("fps_avg"), "low1": st10.get("low1"), "low01": st10.get("low01"), "ft_p99": st10.get("p99"),
        "frames": _compress(wf),
        "fps_s": sorted([k, v] for k, v in fps_s.items() if k < int(now)),
        "hitches": hitches[-200:],
        "src": frames[-1]["type"] if frames else None,
        "pmode": {k: pmode.get(k) for k in ("runtime", "present_mode", "sync_interval", "tearing")} if pmode else None,
        "bott": bott,
        "win_stats": _extended(wdt), "hist": _hist(wdt, target_ms),
        "sess_stats": _session_stats(session, sc),
        "sys": snap["sys"][-max(240, int(win / 0.5) + 10):],
        "events": list(reversed(snap["events"][-120:])),
        "marks": [[e["ts"], e.get("name")] for e in snap["events"] if e["type"] == "mark" and e.get("src") == "panel"],
        "counts": snap["counts"],
        "extras": extras,
    }


# ---------------------------------------------------------------- acciones del panel
def _advisor():
    try:
        from . import advisor
        return advisor
    except Exception:
        return None


def _t(key, **kw):
    try:
        from .i18n import t
        return t("live." + key, **kw)
    except Exception:
        return key


def _label_cases(adv, cases):
    """Añade etiquetas traducidas (categoría, dificultad, fiabilidad, señales) a cada caso."""
    lab = getattr(adv, "label", None)
    sig = getattr(adv, "signal_text", None)
    out = []
    for c in cases:
        c = dict(c)
        if lab:
            c["_cat"], c["_diff"], c["_data"] = (lab("cat", c.get("categoria")), lab("diff", c.get("dificultad")),
                                                  lab("data", c.get("datos")))
        if sig and c.get("_match"):
            c["_match"] = [sig(k)["nombre"] for k in c["_match"]]
        out.append(c)
    return out


def _diag(session):
    adv = _advisor()
    if not adv:
        return {"error": _t("no_module")}
    try:
        d = adv.diagnose_live(live_payload(session, 30))
        d["cases"] = _label_cases(adv, d.get("cases", []))
        return d
    except Exception as e:
        return {"error": f"{_t('diag_fail')}: {e}"}


def _kb(q, cat):
    adv = _advisor()
    if not adv:
        return {"error": _t("no_module"), "cases": [], "cats": []}
    try:
        kb = adv.load_kb()
        lab = getattr(adv, "label", lambda k, v: v)
        cats = sorted({c["categoria"] for c in kb["casos"]})
        return {"cases": _label_cases(adv, adv.search(q, cat or None)), "cats": [[c, lab("cat", c)] for c in cats]}
    except Exception as e:
        return {"error": str(e), "cases": [], "cats": []}


def render_page():
    """PAGE con los textos en el idioma activo ({{clave}} -> t('live.clave'))."""
    import html
    import re
    try:
        from .i18n import LANGS, get_lang, t
        lang = get_lang()
    except Exception:
        LANGS, lang, t = {"es": "Español"}, "es", (lambda k, default=None, **kw: default or k)
    try:
        L = {k[5:]: v for k, v in _live_keys(t).items()}
    except Exception:
        L = {}
    for k in ("symptom", "cause", "fix", "before_after", "lessons", "sources"):
        L["h_" + k] = t("kb.h." + k)
    L["body_note"] = t("kb.body_lang_note", default="")
    L["engine"] = t("diag.engine", default="motor: {engine}")
    opts = "".join(f'<option value="{c}"{" selected" if c == lang else ""}>{html.escape(n)}</option>' for c, n in LANGS.items())
    sub = {"@lang": lang, "@L": json.dumps(L, ensure_ascii=False).replace("</", "<\\/"), "@langopts": opts,
           "@similar": html.escape(str(L.get("similar", "Casos parecidos")))}
    return re.sub(r"\{\{(@?\w+)\}\}", lambda m: sub[m.group(1)] if m.group(1) in sub else html.escape(str(L.get(m.group(1), m.group(1)))), PAGE)


def _live_keys(t):
    from .i18n import _load  # noqa: F401  (solo para comprobar que existe el módulo)
    keys = [k for k in _load("es") if k.startswith("live.")]
    return {k: t(k) for k in keys}


def _sessions(out_dir, current):
    rows = []
    try:
        names = os.listdir(out_dir)
    except OSError:
        return rows
    for n in names:
        if not n.endswith(".html"):
            continue
        p = os.path.join(out_dir, n)
        base = n[:-5].replace("_parcial", "")
        summ = {}
        sp = os.path.join(out_dir, base + ".summary.json")
        if os.path.exists(sp) and "_parcial" not in n:
            try:
                with open(sp, encoding="utf-8") as f:
                    s = json.load(f)
                summ = {"fps": (s.get("fps") or {}).get("fps_avg"), "low1": (s.get("fps") or {}).get("low1"),
                        "dur": s.get("duration"), "issues": sum(1 for x in s.get("findings", []) if x.get("sev") in ("bad", "warn"))}
            except Exception:
                pass
        rows.append({"name": n, "mtime": os.path.getmtime(p), "partial": "_parcial" in n,
                     "current": base == current, **summ})
    rows.sort(key=lambda r: -r["mtime"])
    return rows


def _partial_report(session):
    from .analyzer import analyze
    from .report import render
    from .session import load_records
    session.flush()
    recs = load_records(session.path)
    meta = next((r for r in recs if r["type"] == "meta"), {})
    res = analyze(recs, meta.get("target_fps") or 60)
    out = session.path.rsplit(".", 1)[0] + "_parcial.html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(res))
    return os.path.basename(out), res


def _csv(session):
    from .session import load_records
    session.flush()
    recs = [r for r in load_records(session.path) if r["type"] in ("present", "frame")]
    pres = [r for r in recs if r["type"] == "present"]
    if pres:
        sc = main_swapchain(pres)
        recs = [r for r in pres if r.get("sc") == sc]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["TimeInSeconds", "MsBetweenPresents", "MsGPUBusy", "MsCPUBusy", "MsUntilDisplayed"])
    for r in recs:
        w.writerow([r["ts"], r.get("dt"), r.get("gpu_ms", ""), r.get("cpu_ms", ""), r.get("latency_ms", "")])
    return buf.getvalue().encode("utf-8-sig")


PAGE = r"""<!doctype html><html lang="{{@lang}}"><head><meta charset="utf-8">
<title>GV//OPTIMIZER · {{title}}</title><script>const L={{@L}};</script><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0a0e14;--panel:#0f1620;--panel2:#0c131b;--line:#13324a;--tx:#c8ffe9;--mut:#4fa3c7;--dim:#2b5a73;
--g:#00ff9c;--c:#00e5ff;--b:#00b4ff;--warn:#ffd23f;--bad:#ff3d6e;--m:#c77dff;--glow:0 0 8px rgba(0,255,156,.35)}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.45 "Cascadia Mono","Cascadia Code",Consolas,ui-monospace,monospace}
body:before{content:"";position:fixed;inset:0;pointer-events:none;z-index:9;
 background:repeating-linear-gradient(0deg,rgba(0,0,0,.18) 0 1px,transparent 1px 3px)}
a{color:var(--c)}button,select,input{font:inherit;color:var(--tx);background:var(--panel2);border:1px solid var(--line);border-radius:4px;padding:5px 10px}
button{cursor:pointer;color:var(--g)}button:hover{border-color:var(--g);box-shadow:var(--glow)}button.on{background:#06301f;border-color:var(--g)}
input:focus,select:focus{outline:none;border-color:var(--c)}
header{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;padding:10px 18px;border-bottom:1px solid var(--line);background:linear-gradient(180deg,#0d1a24,#0a0e14)}
.logo{color:var(--g);font-weight:700;font-size:17px;letter-spacing:.06em;text-shadow:var(--glow)}.logo span{color:var(--c)}
.rec{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--bad);margin-right:6px;animation:bl 1.2s infinite}
.rec.off{background:var(--dim);animation:none}@keyframes bl{50%{opacity:.25}}
.hd{color:var(--mut)}.hd b{color:var(--tx);font-weight:400}.sp{flex:1}
#hw{flex-basis:100%;color:var(--dim);font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
nav{display:flex;gap:2px;padding:0 18px;border-bottom:1px solid var(--line)}
nav a{padding:8px 14px;color:var(--mut);text-decoration:none;border-bottom:2px solid transparent;cursor:pointer}
nav a.on{color:var(--g);border-color:var(--g);text-shadow:var(--glow)}nav a i{font-style:normal;color:var(--bad)}
.tab{display:none;padding:12px 18px 24px}.tab.on{display:block}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:8px;margin-bottom:10px}
.k{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:8px 10px;position:relative;overflow:hidden}
.k small{color:var(--mut);font-size:11px;display:block;white-space:nowrap}.k b{display:block;font-size:22px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--g)}
.k b.w{color:var(--warn)}.k b.x{color:var(--bad)}.k b.n{color:var(--c)}
.k em{font-style:normal;font-size:11px;color:var(--dim)}
.cols{display:grid;grid-template-columns:minmax(0,2.1fr) minmax(300px,1fr);gap:10px}
.c{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px;margin-bottom:10px}
.c h2{font-size:11px;color:var(--c);margin:0 0 8px;font-weight:600;text-transform:uppercase;letter-spacing:.08em;display:flex;gap:8px;align-items:center}
.c h2 .lg{color:var(--mut);text-transform:none;letter-spacing:0;font-weight:400}
.lg i{display:inline-block;width:10px;height:3px;margin:0 4px 2px 8px;vertical-align:middle}
canvas{width:100%;display:block}.h1{height:200px}.h2{height:130px}.h3{height:110px}
.bott{display:flex;height:22px;border-radius:4px;overflow:hidden;border:1px solid var(--line);margin:4px 0 6px}
.bott div{display:flex;align-items:center;justify-content:center;font-size:11px;color:#001a10;min-width:0;overflow:hidden;white-space:nowrap;transition:width .4s}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:3px 6px;text-align:right;border-bottom:1px solid var(--line)}
th{color:var(--mut);font-weight:400}td:first-child,th:first-child{text-align:left;color:var(--mut)}
.vbar{display:flex;height:14px;border-radius:3px;overflow:hidden;margin:6px 0 2px}.vlab{display:flex;justify-content:space-between;font-size:10px;color:var(--mut)}
#ev{height:300px;overflow:auto;font-size:12px}#ev div{padding:2px 0;border-bottom:1px solid #0e2433;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.error{color:var(--bad)}.warning{color:var(--warn)}.mark{color:var(--m)}.event{color:var(--b)}.info{color:var(--mut)}
.flt{display:flex;gap:4px;margin-left:auto}.flt button{padding:1px 7px;font-size:11px}
.muted{color:var(--mut)}.dim{color:var(--dim)}
.sig{border-left:3px solid var(--warn);padding:8px 12px;margin-bottom:8px;background:var(--panel2)}
.sig b{color:var(--warn)}.sig ul{margin:6px 0 0 18px;padding:0}.sig li{margin:2px 0}
.case{border:1px solid var(--line);border-radius:6px;padding:10px 12px;margin-bottom:8px;background:var(--panel2)}
.case h3{margin:0 0 4px;font-size:14px;color:var(--g)}.case .tags span{display:inline-block;font-size:10px;border:1px solid var(--line);border-radius:3px;padding:0 5px;margin:0 4px 4px 0;color:var(--mut)}
.case p{margin:4px 0}.case p b{color:var(--c);font-weight:400}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
#toast{position:fixed;right:18px;bottom:18px;background:#06301f;border:1px solid var(--g);padding:8px 14px;border-radius:5px;box-shadow:var(--glow);display:none;z-index:10}
.rep{display:flex;gap:12px;align-items:center;padding:7px 4px;border-bottom:1px solid var(--line)}.rep .n{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
kbd{border:1px solid var(--line);border-radius:3px;padding:0 4px;font-size:10px;color:var(--mut)}
@media(max-width:1000px){.cols,.grid2{grid-template-columns:1fr}}
</style></head><body>
<header>
 <div class="logo">GV<span>//</span>OPTIMIZER</div>
 <div class="hd"><span id="recd" class="rec"></span><b id="proc">—</b></div>
 <div class="hd">T <b id="t">00:00</b></div>
 <div class="hd" id="src"></div><div class="hd" id="pm"></div>
 <div class="sp"></div>
 <select id="win" title="{{win_tip}}"><option value="10">10 s</option><option value="30" selected>30 s</option><option value="60">60 s</option><option value="120">120 s</option></select>
 <button id="bMark" title="{{mark_tip}}">⚑ {{mark}} <kbd>M</kbd></button>
 <button id="bPause" title="{{pause_tip}}">❚❚ {{pause}} <kbd>P</kbd></button>
 <button id="bRep" title="{{partial_tip}}">▤ {{partial}}</button>
 <a href="/api/export.csv" download><button>⇩ CSV</button></a>
 <select id="lang" title="{{lang}}">{{@langopts}}</select>
 <div id="hw"></div>
</header>
<nav><a data-t="live" class="on">{{tab_live}}</a><a data-t="diag">{{tab_diag}} <i id="dgn"></i></a><a data-t="kb">{{tab_kb}}</a><a data-t="rep">{{tab_rep}}</a></nav>

<section class="tab on" id="live">
 <div class="kpis">
  <div class="k"><small>{{k_fps}}</small><b id="fps">—</b><em id="tgt"></em></div>
  <div class="k"><small>{{k_low1}}</small><b id="low">—</b></div>
  <div class="k"><small>{{k_low01}}</small><b id="low01">—</b></div>
  <div class="k"><small>{{k_p99}}</small><b id="p99" class="n">—</b><em>ms</em></div>
  <div class="k"><small>{{k_cpu}}</small><b id="cpu" class="n">—</b></div>
  <div class="k"><small>GPU</small><b id="gpu" class="n">—</b></div>
  <div class="k"><small>VRAM</small><b id="vram" class="n">—</b><em id="vramt"></em></div>
  <div class="k"><small>{{k_ram}}</small><b id="ram" class="n">—</b><em>MB</em></div>
  <div class="k"><small>{{k_lat}}</small><b id="lat" class="n">—</b><em>{{lat_sub}}</em></div>
  <div class="k"><small>{{k_err}}</small><b id="err">—</b></div>
 </div>
 <div class="cols">
  <div>
   <div class="c"><h2>{{c_ft}} <span class="lg"><i style="background:var(--c)"></i>{{lg_frame}}<i style="background:var(--b);opacity:.6"></i>GPU busy<i style="background:var(--g)"></i>{{lg_target}}<i style="background:var(--bad)"></i>{{lg_hitch}}<i style="background:var(--m)"></i>{{lg_mark}}</span></h2><canvas id="cft" class="h1"></canvas></div>
   <div class="c"><h2>{{c_fps}}</h2><canvas id="cfps" class="h3"></canvas></div>
   <div class="grid2">
    <div class="c"><h2>{{c_use}} <span class="lg"><i style="background:var(--c)"></i>CPU<i style="background:var(--warn)"></i>{{lg_thread}}<i style="background:var(--g)"></i>GPU</span></h2><canvas id="cu" class="h2"></canvas></div>
    <div class="c"><h2>{{c_mem}} <span class="lg"><i style="background:var(--m)"></i>RAM<i style="background:var(--g)"></i>VRAM</span></h2><canvas id="cm" class="h2"></canvas></div>
   </div>
   <div class="grid2">
    <div class="c"><h2>{{c_io}} <span class="lg"><i style="background:var(--b)"></i>{{lg_read}}<i style="background:var(--warn)"></i>{{lg_write}}</span></h2><canvas id="cio" class="h3"></canvas></div>
    <div class="c"><h2>{{c_sdk}}</h2><div id="ex" class="muted">{{sdk_none}}</div></div>
   </div>
  </div>
  <div>
   <div class="c"><h2>{{c_bott}}</h2>
    <div class="bott"><div id="bG" style="background:var(--g);width:0">GPU</div><div id="bC" style="background:var(--warn);width:0">CPU</div><div id="bO" style="background:var(--dim);width:100%;color:var(--tx)">—</div></div>
    <div id="bTxt" class="muted" style="font-size:12px">{{bott_need}}</div></div>
   <div class="c"><h2>{{c_stats}}</h2>
    <table><thead><tr><th></th><th id="wl"></th><th>{{col_sess}}</th></tr></thead><tbody id="stt"></tbody></table>
    <div style="margin-top:10px" class="muted">{{var}} <span class="dim">{{var_win}}</span></div>
    <div class="vbar" id="vbar"></div><div class="vlab"><span>&lt;2 ms</span><span>2-4</span><span>4-8</span><span>&gt;8 ms</span></div></div>
   <div class="c"><h2>{{c_hist}}</h2><canvas id="chist" class="h3"></canvas></div>
   <div class="c"><h2>{{c_ev}} <span class="flt"><button data-f="all" class="on">{{f_all}}</button><button data-f="error">{{f_err}}</button><button data-f="event">{{f_ev}}</button><button data-f="mark">{{f_mark}}</button></span></h2><div id="ev"></div></div>
  </div>
 </div>
</section>

<section class="tab" id="diag">
 <div class="c"><h2>{{diag_title}} <span class="lg" id="dgTime"></span><span class="flt"><button id="bDiag">↻ {{refresh}}</button></span></h2>
  <div class="muted" style="margin-bottom:8px">{{diag_intro}}</div>
  <div id="dgEng" class="dim"></div><div id="dgSig"></div></div>
 <div class="c"><h2>{{@similar}}</h2><div id="dgCases" class="muted">—</div></div>
</section>

<section class="tab" id="kb">
 <div class="c"><h2>{{kb_title}}</h2>
  <div style="display:flex;gap:8px;margin-bottom:10px"><input id="q" placeholder="{{kb_ph}}" style="flex:1"><select id="cat"><option value="">{{kb_allcat}}</option></select></div>
  <div id="kbList" class="muted">{{loading}}</div></div>
</section>

<section class="tab" id="rep">
 <div class="c"><h2>{{rep_title}} <span class="flt"><button id="bRep2">▤ {{rep_gen}}</button><a href="/api/export.csv" download><button>⇩ {{rep_csv}}</button></a></span></h2>
  <div class="muted" style="margin-bottom:8px">{{rep_note}}</div>
  <div id="repList">—</div></div>
</section>
<div id="toast"></div>

<script>
const $=id=>document.getElementById(id);
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmtT=s=>{s=Math.max(0,Math.floor(s));return String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0')};
const tr=(k,o={})=>String(L[k]??k).replace(/\{(\w+)\}/g,(m,x)=>o[x]??m);
const n=(v,d=0)=>v==null||isNaN(v)?'—':Number(v).toFixed(d);
let paused=false,evf='all',last=null,tabNow='live';
function toast(t){const e=$('toast');e.innerHTML=t;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(()=>e.style.display='none',3500)}
function setup(cv){const r=devicePixelRatio||1,w=cv.clientWidth,h=cv.clientHeight;cv.width=w*r;cv.height=h*r;const g=cv.getContext('2d');g.scale(r,r);return [g,w,h]}
function chart(cv,o){
  const [g,w,h]=setup(cv),pl=38,pb=14,pw=w-pl-4,ph=h-pb-4,[x0,x1]=o.x,ym=o.ymax;
  g.font='10px Cascadia Mono,Consolas,monospace';g.lineWidth=1;
  const X=x=>pl+pw*(x-x0)/Math.max(x1-x0,1e-6),Y=y=>4+ph-ph*Math.min(Math.max(y,0)/ym,1);
  for(let i=0;i<=4;i++){const y=Y(ym*i/4);g.strokeStyle=css('--line');g.beginPath();g.moveTo(pl,y);g.lineTo(w,y);g.stroke();g.fillStyle=css('--dim');g.fillText((ym*i/4).toFixed(ym<10?1:0),2,y+3)}
  g.fillStyle=css('--dim');for(let t=Math.ceil(x0/10)*10;t<=x1;t+=x1-x0>60?30:10)g.fillText(fmtT(t),X(t)-14,h-2);
  for(const m of o.marks||[]){if(m[0]<x0)continue;g.strokeStyle=css('--m');g.setLineDash([2,3]);g.beginPath();g.moveTo(X(m[0]),4);g.lineTo(X(m[0]),4+ph);g.stroke();g.setLineDash([]);g.fillStyle=css('--m');g.fillText('⚑ '+(m[1]||''),X(m[0])+3,13)}
  for(const s of o.series){
    if(s.ref!=null){g.strokeStyle=s.color;g.setLineDash([5,4]);g.beginPath();g.moveTo(pl,Y(s.ref));g.lineTo(w,Y(s.ref));g.stroke();g.setLineDash([]);continue}
    if(s.bars){g.fillStyle=s.color;const bw=Math.max(1,pw/Math.max(1,x1-x0)-1);for(const [x,y] of s.data){g.globalAlpha=s.alpha||1;g.fillRect(X(x),Y(y),bw,4+ph-Y(y))}g.globalAlpha=1;continue}
    g.strokeStyle=s.color;g.lineWidth=s.lw||1.3;g.globalAlpha=s.alpha||1;g.beginPath();let f=1;
    for(const [x,y] of s.data){if(y==null){f=1;continue}f?g.moveTo(X(x),Y(y)):g.lineTo(X(x),Y(y));f=0}g.stroke();g.globalAlpha=1;g.lineWidth=1}
  for(const p of o.dots||[]){if(p[0]<x0)continue;g.fillStyle=css('--bad');g.beginPath();g.arc(X(p[0]),Y(p[1]),3,0,7);g.fill()}
}
function hist(cv,hd,tms){
  const [g,w,h]=setup(cv),b=hd.bins;if(!b.length)return;const mx=Math.max(...b),bw=w/b.length;
  b.forEach((v,i)=>{const x=i*hd.w,hh=(h-14)*v/mx;g.fillStyle=x>tms*2?css('--bad'):x>tms*1.05?css('--warn'):css('--g');g.globalAlpha=.85;g.fillRect(i*bw,h-14-hh,Math.max(1,bw-1),hh)});
  g.globalAlpha=1;g.fillStyle=css('--dim');g.font='10px Consolas,monospace';
  for(let i=0;i<b.length;i+=Math.ceil(b.length/6))g.fillText((i*hd.w).toFixed(0)+'ms',i*bw,h-2);
}
function cls(v,good,ok){return v==null?'':v>=good?'':v>=ok?'w':'x'}
function render(d){
  const T=d.target,tms=1000/T;
  $('proc').textContent=d.meta.process||L.solo_sdk;$('t').textContent=fmtT(d.now);
  $('src').innerHTML=d.src==='present'?'FPS: <b>PresentMon</b>':d.src==='frame'?'FPS: <b>SDK</b>':'<span style="color:var(--warn)">'+L.no_frames+'</span>';
  $('pm').innerHTML=d.pmode?`<b>${esc(d.pmode.runtime)}</b> ${esc(d.pmode.present_mode)}${d.pmode.sync_interval==='0'?' · VSync off':d.pmode.sync_interval?' · VSync '+esc(d.pmode.sync_interval):''}`:'';
  $('hw').textContent=d.meta.hw_line||'';
  $('fps').textContent=n(d.fps,1);$('fps').className=cls(d.fps,T*.95,T*.6);$('tgt').textContent=tr('target',{n:T});
  $('low').textContent=n(d.low1,1);$('low').className=cls(d.low1,T*.75,T*.4);
  $('low01').textContent=n(d.low01,1);$('low01').className=cls(d.low01,T*.6,T*.3);
  $('p99').textContent=n(d.ft_p99,1);
  const s=d.sys[d.sys.length-1]||{};
  $('cpu').textContent=n(s.cpu_proc??s.cpu)+'/'+n(s.hot_thread);
  $('gpu').textContent=n(s.gpu_proc??s.gpu)+'%';
  const vt=s.vram_total_mb||(d.meta.hw||{}).vram_mb;
  $('vram').textContent=n(s.vram_mb);$('vramt').textContent=vt?tr('vram_of',{n:n(vt)}):'MB';$('vram').className=vt&&s.vram_mb>vt*.9?'x':vt&&s.vram_mb>vt*.8?'w':'n';
  $('ram').textContent=n(s.private_mb);
  $('lat').textContent=d.bott&&d.bott.latency!=null?n(d.bott.latency,1):'—';
  const ne=d.counts.log_error||0;$('err').textContent=ne+' / '+(d.counts.log_warning||0);$('err').className=ne?'x':(d.counts.log_warning?'w':'');
  // cuello de botella
  const b=d.bott;if(b){const o=Math.max(0,100-b.gpu-b.cpu);$('bG').style.width=b.gpu+'%';$('bC').style.width=b.cpu+'%';$('bO').style.width=o+'%';
    $('bG').textContent=b.gpu>8?'GPU '+b.gpu+'%':'';$('bC').textContent=b.cpu>8?'CPU '+b.cpu+'%':'';$('bO').textContent=o>12?L.bott_other+' '+o+'%':'';
    const v=b.gpu>=60?`<b style="color:var(--g)">${L.bott_gpu}</b>: ${L.bott_gpu_tip}`:b.cpu>=40?`<b style="color:var(--warn)">${L.bott_cpu}</b>: ${L.bott_cpu_tip}`:o>=60?`<b style="color:var(--c)">${L.bott_none}</b>: ${L.bott_none_tip}`:L.bott_mixed;
    $('bTxt').innerHTML=`${v}<br>frame ${n(b.ft_ms,2)} ms · GPU busy ${n(b.gpu_ms,2)} ms · CPU busy ${n(b.cpu_ms,2)} ms`}
  // estadísticas
  const W=d.win_stats||{},S=d.sess_stats||{};$('wl').textContent=d.win+' s';
  const rows=[[L.s_fps,'fps_avg',1],['1% low','low1',1],['0.1% low','low01',1],[L.s_ftavg,'ft_avg',2],['p50 ms','p50',2],['p95 ms','p95',2],['p99 ms','p99',2],[L.s_max,'max',1],[L.s_stut,'stutter_pct',2],[L.s_stutn,'stutter_n',0],[L.s_frames,'frames',0]];
  $('stt').innerHTML=rows.map(r=>`<tr><td>${r[0]}</td><td>${n(W[r[1]],r[2])}</td><td>${n(S[r[1]],r[2])}</td></tr>`).join('');
  const v=W.variance||[0,0,0,0],vc=['--g','--c','--warn','--bad'];
  $('vbar').innerHTML=v.map((x,i)=>`<div title="${x}%" style="width:${x}%;background:var(${vc[i]})"></div>`).join('');
  if(paused||tabNow!=='live')return;
  const x1=d.now,x0=Math.max(0,x1-d.win),fr=d.frames;
  const mx=Math.max(tms*2.2,...fr.map(f=>f[1]))*1.08;
  chart($('cft'),{x:[x0,x1],ymax:Math.min(mx,Math.max(tms*6,(d.win_stats.p99||tms)*2.5)),marks:d.marks,dots:d.hitches,
    series:[{data:fr.filter(f=>f[2]!=null).map(f=>[f[0],f[2]]),color:css('--b'),alpha:.45,lw:1},{data:fr.map(f=>[f[0],f[1]]),color:css('--c')},{ref:tms,color:css('--g')},{ref:tms*2,color:css('--bad')}]});
  const fs=d.fps_s.filter(p=>p[0]>=x0);
  chart($('cfps'),{x:[x0,x1],ymax:Math.max(T*1.15,...fs.map(p=>p[1]))*1.05,marks:d.marks,series:[{data:fs,bars:true,color:css('--g'),alpha:.6},{ref:T,color:css('--c')}]});
  const sy=d.sys.filter(r=>r.ts>=x0);
  chart($('cu'),{x:[x0,x1],ymax:100,series:[{data:sy.map(r=>[r.ts,r.cpu_proc??r.cpu]),color:css('--c')},{data:sy.map(r=>[r.ts,r.hot_thread]),color:css('--warn')},{data:sy.map(r=>[r.ts,r.gpu_proc??r.gpu]),color:css('--g')}]});
  const mm=Math.max(100,vt||0,...sy.map(r=>Math.max(r.private_mb||0,r.vram_mb||0)))*1.1;
  chart($('cm'),{x:[x0,x1],ymax:mm,series:[{data:sy.map(r=>[r.ts,r.private_mb]),color:css('--m')},{data:sy.map(r=>[r.ts,r.vram_mb]),color:css('--g')},vt?{ref:vt,color:css('--bad')}:{data:[]}]});
  const im=Math.max(10,...sy.map(r=>Math.max(r.io_read_mbs||0,r.io_write_mbs||0)))*1.15;
  chart($('cio'),{x:[x0,x1],ymax:im,series:[{data:sy.map(r=>[r.ts,r.io_read_mbs]),color:css('--b')},{data:sy.map(r=>[r.ts,r.io_write_mbs]),color:css('--warn')}]});
  hist($('chist'),d.hist,tms);
  const ex=Object.entries(d.extras);if(ex.length)$('ex').innerHTML=ex.map(([k,v])=>`<div style="display:inline-block;margin:0 18px 6px 0"><b style="color:var(--g);font-size:16px">${Number(v).toLocaleString('es',{maximumFractionDigits:1})}</b> <span class="muted">${esc(k)}</span></div>`).join('');
  const evs=d.events.filter(e=>evf==='all'||(evf==='error'?(e.type==='log'&&(e.level==='error'||e.level==='warning')):e.type===evf));
  $('ev').innerHTML=evs.map(e=>{const c=e.type==='log'?e.level:e.type;
    const t=e.type==='event'?`[${e.cat||'?'}] ${e.name||''} ${e.ms!=null?n(e.ms,1)+' ms':''}`:e.type==='log'?`${e.level}: ${e.msg}`:e.name==='present_mode'?`▶ ${L.mode}: ${e.runtime} ${e.present_mode}`:`⚑ ${e.name}`;
    return `<div class="${esc(c)}">${fmtT(e.ts)} ${esc(t)}</div>`}).join('')||`<div class="dim">${L.no_events}</div>`;
}
async function tick(){
  try{const d=await (await fetch('/api/live?win='+$('win').value)).json();last=d;$('recd').className='rec';render(d)}
  catch(e){$('recd').className='rec off';$('t').textContent=L.disconnected}
}
// ---- diagnóstico / casos / reportes
function caseHTML(c){
  const src=(c.fuentes||[]).map(f=>`<a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.titulo||f.url)}</a>`).join(' · ');
  const tags=[c._cat||c.categoria,c.motor,c.api,c._diff||c.dificultad,c._data||c.datos].filter(Boolean).map(t=>`<span>${esc(t)}</span>`).join('');
  return `<div class="case"><h3>${esc(c.juego)} <span class="dim">${esc(c['año']||'')}</span></h3><div class="tags">${tags}${(c._match||[]).map(m=>`<span style="color:var(--warn)">≈ ${esc(m)}</span>`).join('')}</div>
   <p><b>${L.h_symptom}</b> ${esc(c.sintoma)}</p><p><b>${L.h_cause}</b> ${esc(c.causa)}</p><p><b>${L.h_fix}</b> ${esc(c.solucion)}</p>
   ${c.antes_despues?`<p><b>${L.h_before_after}</b> ${esc(typeof c.antes_despues==='string'?c.antes_despues:JSON.stringify(c.antes_despues))}</p>`:''}
   ${c.lecciones?`<p><b>${L.h_lessons}</b> ${esc(Array.isArray(c.lecciones)?c.lecciones.join(' · '):c.lecciones)}</p>`:''}
   ${src?`<p class="dim">${L.h_sources}: ${src}</p>`:''}</div>`}
async function diag(){
  try{const d=await (await fetch('/api/diag')).json();
    if(d.error){$('dgSig').innerHTML=`<div class="muted">${esc(d.error)}</div>`;return}
    $('dgTime').textContent=L.updated+' '+new Date().toLocaleTimeString();
    $('dgEng').textContent=d.engine?tr('engine',{engine:d.engine}).replace(/^[\s·]+/,''):'';
    $('dgn').textContent=d.signals.length?'●'+d.signals.length:'';
    $('dgSig').innerHTML=d.signals.length?d.signals.map(s=>`<div class="sig"><b>${esc(s.nombre)}</b> <span class="muted">— ${esc(s.why)}</span><div class="dim">${esc(s.explica)}</div>${s.tu_puedes&&s.tu_puedes.length?'<ul>'+s.tu_puedes.map(t=>`<li>${esc(t)}</li>`).join('')+'</ul>':''}</div>`).join(''):`<div style="color:var(--g)">${L.no_signals}</div>`;
    $('dgCases').innerHTML=d.cases.length?d.cases.map(caseHTML).join(''):`<span class="muted">${L.no_cases}</span>`;
  }catch(e){}
}
let kbT;async function kb(){
  const d=await (await fetch('/api/kb?q='+encodeURIComponent($('q').value)+'&cat='+encodeURIComponent($('cat').value))).json();
  if($('cat').options.length<=1)for(const c of d.cats||[])$('cat').add(new Option(c[1],c[0]));
  $('kbList').innerHTML=d.error?esc(d.error):(`<div class="dim" style="margin-bottom:6px">${tr('n_cases',{n:d.cases.length})}${L.body_note?' · '+esc(L.body_note):''}</div>`+d.cases.map(caseHTML).join(''));
}
async function reps(){
  const d=await (await fetch('/api/sessions')).json();
  $('repList').innerHTML=d.length?d.map(r=>`<div class="rep"><span class="n">${r.current?'<b style="color:var(--g)">● </b>':''}<a href="/sessions/${encodeURIComponent(r.name)}" target="_blank">${esc(r.name)}</a></span>
   ${r.partial?`<span class="dim">${L.partial_tag}</span>`:''}${r.fps!=null?`<span>${n(r.fps,1)} FPS</span><span class="muted">1% ${n(r.low1,1)}</span>`:''}${r.dur!=null?`<span class="muted">${fmtT(r.dur)}</span>`:''}${r.issues?`<span style="color:var(--warn)">${tr('warnings',{n:r.issues})}</span>`:''}
   <span class="dim">${new Date(r.mtime*1000).toLocaleString()}</span></div>`).join(''):`<span class="muted">${L.no_reports}</span>`;
}
async function partial(){
  toast(L.generating);
  try{const r=await (await fetch('/api/report',{method:'POST'})).json();
    if(r.error){toast(L.error+': '+esc(r.error));return}
    toast(L.rep_ready+' · <a href="'+r.url+'" target="_blank">'+L.open+'</a>');window.open(r.url,'_blank');reps()}catch(e){toast(L.rep_fail)}
}
async function mark(){
  const name=prompt(L.mark_prompt,L.mark_default);if(name===null)return;
  await fetch('/api/mark',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});toast('⚑ '+L.mark_saved+': '+esc(name))
}
function pause(){paused=!paused;$('bPause').classList.toggle('on',paused);$('bPause').innerHTML=(paused?'▶ '+L.resume:'❚❚ '+L.pause)+' <kbd>P</kbd>';if(!paused&&last)render(last)}
document.querySelectorAll('nav a').forEach(a=>a.onclick=()=>{document.querySelectorAll('nav a,.tab').forEach(e=>e.classList.remove('on'));a.classList.add('on');$(a.dataset.t).classList.add('on');tabNow=a.dataset.t;
  if(tabNow==='diag')diag();if(tabNow==='kb')kb();if(tabNow==='rep')reps();if(tabNow==='live'&&last)render(last)});
document.querySelectorAll('.flt button[data-f]').forEach(b=>b.onclick=()=>{document.querySelectorAll('.flt button[data-f]').forEach(x=>x.classList.remove('on'));b.classList.add('on');evf=b.dataset.f;if(last)render(last)});
$('bMark').onclick=mark;$('bPause').onclick=pause;$('bRep').onclick=partial;$('bRep2').onclick=partial;$('bDiag').onclick=diag;
$('lang').onchange=async()=>{await fetch('/api/lang',{method:'POST',body:JSON.stringify({lang:$('lang').value})});location.reload()};
$('q').oninput=()=>{clearTimeout(kbT);kbT=setTimeout(kb,250)};$('cat').onchange=kb;$('win').onchange=tick;
addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;if(e.key==='m'||e.key==='M')mark();if(e.key==='p'||e.key==='P')pause()});
addEventListener('resize',()=>last&&render(last));
setInterval(tick,500);setInterval(diag,5000);tick();diag();
</script></body></html>"""


class LiveServer:
    def __init__(self, session, port=7778):
        sess = session
        out_dir = os.path.dirname(session.path)
        current = os.path.basename(session.path).rsplit(".", 1)[0]

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body, ctype="application/json", code=200, extra=None):
                if not isinstance(body, bytes):
                    body = json.dumps(body, ensure_ascii=False, default=str).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                try:
                    if u.path == "/api/live":
                        win = min(600, max(5, int((q.get("win") or ["30"])[0])))
                        self._send(live_payload(sess, win))
                    elif u.path == "/api/diag":
                        self._send(_diag(sess))
                    elif u.path == "/api/kb":
                        self._send(_kb((q.get("q") or [""])[0], (q.get("cat") or [""])[0]))
                    elif u.path == "/api/sessions":
                        self._send(_sessions(out_dir, current))
                    elif u.path == "/api/export.csv":
                        self._send(_csv(sess), "text/csv; charset=utf-8",
                                   extra={"Content-Disposition": f'attachment; filename="{current}_frametimes.csv"'})
                    elif u.path.startswith("/sessions/"):
                        name = os.path.basename(unquote(u.path[len("/sessions/"):]))
                        p = os.path.join(out_dir, name)
                        if not name.endswith(".html") or not os.path.isfile(p):
                            self.send_error(404)
                            return
                        with open(p, "rb") as f:
                            self._send(f.read(), "text/html; charset=utf-8")
                    elif u.path in ("/", "/index.html"):
                        self._send(render_page().encode(), "text/html; charset=utf-8")
                    else:
                        self.send_error(404)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self):
                u = urlparse(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                try:
                    if u.path == "/api/mark":
                        try:
                            name = str(json.loads(body or b"{}").get("name") or "marca")[:80]
                        except ValueError:
                            name = "marca"
                        sess.write("mark", name=name, src="panel")
                        self._send({"ok": True})
                    elif u.path == "/api/lang":
                        try:
                            from .i18n import set_lang
                            set_lang(str(json.loads(body or b"{}").get("lang")))
                            self._send({"ok": True})
                        except Exception as e:
                            self._send({"error": str(e)})
                    elif u.path == "/api/report":
                        try:
                            name, res = _partial_report(sess)
                            self._send({"url": "/sessions/" + name, "fps": res.get("fps")})
                        except Exception as e:
                            self._send({"error": str(e)})
                    else:
                        self.send_error(404)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.url = f"http://127.0.0.1:{port}/"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
