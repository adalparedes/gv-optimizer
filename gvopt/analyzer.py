"""Analiza una sesión grabada y genera hallazgos (problemas + recomendaciones)."""
import bisect
from collections import Counter, defaultdict
from statistics import median

from .i18n import t
from .stats import fps_stats, linreg, pct

# claves internas de causas de tirones -> sufijo de traducción (cause.lbl.* / cause.*)
CAUSE_KEY = {"shader": "shader", "animation": "animation", "asset": "asset", "load": "load", "scene": "scene",
             "gc": "gc", "physics": "physics", "streaming de disco": "disk", "error/excepción": "error",
             "sin evento asociado": "none"}


def cause_label(c):
    k = CAUSE_KEY.get(c)
    return t("cause.lbl." + k) if k else c

SEG = 120  # frames por segmento para la mediana local de detección de tirones
STARTUP_S = 8.0  # segundos iniciales del juego que no cuentan (creación de ventana, shaders de arranque)
PAUSE_MS = 1000.0  # un "frame" de más de 1 s es una carga o pausa, no un tirón


def _detect_cap(frames):
    """Detecta un limitador de FPS: muchos segundos con FPS casi idéntico y por debajo del máximo."""
    if len(frames) < 600:
        return None
    per_sec = Counter(int(f["ts"]) for f in frames)
    vals = [v for _, v in sorted(per_sec.items())[1:-1]]
    if len(vals) < 20:
        return None
    mode = Counter(round(v / 2) * 2 for v in vals).most_common(1)[0][0]  # en pasos de 2 FPS
    near = [v for v in vals if abs(v - mode) <= max(2, mode * 0.015)]
    share = len(near) / len(vals)
    if share >= 0.35 and max(vals) <= mode * 1.08:
        return {"fps": round(sum(near) / len(near)), "share": round(share, 2)}
    return None


def _avg(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return round(sum(vals) / len(vals), 2) if vals else None


def _max(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return round(max(vals), 2) if vals else None


def analyze(records, target_fps=60):
    meta = next((r for r in records if r["type"] == "meta"), {})
    by = defaultdict(list)
    for r in records:
        by[r["type"]].append(r)
    present, sdkf = by["present"], by["frame"]
    sc_counts = Counter(p.get("sc") for p in present)
    main_sc = sc_counts.most_common(1)[0][0] if sc_counts else None
    present = [p for p in present if p.get("sc") == main_sc]
    frames = present if len(present) >= 30 else sdkf
    frames = sorted((f for f in frames if isinstance(f.get("dt"), (int, float)) and f["dt"] > 0),
                    key=lambda f: f["ts"])
    sysr, events, logs, marks = by["sys"], by["event"], by["log"], by["mark"]
    duration = max((r["ts"] for r in records), default=0)
    all_frames = frames

    # Ventana de juego activo: del primer al último frame. Fuera de ella (esperando a que abra el
    # juego, o cerrándose) los datos no representan el rendimiento del juego.
    play_t0 = frames[0]["ts"] if frames else 0.0
    play_t1 = frames[-1]["ts"] if frames else duration
    # Arranque: los primeros segundos (creación de ventana, cambio de modo de pantalla) no cuentan.
    startup_end = play_t0 + STARTUP_S if frames and play_t1 - play_t0 > 60 else play_t0
    pauses = [f for f in frames if f["dt"] > PAUSE_MS]  # pantallas de carga, alt-tab, pausas del sistema
    frames = [f for f in frames if f["ts"] >= startup_end and f["dt"] <= PAUSE_MS] or frames
    play_s = max(play_t1 - startup_end, 1.0) if frames else max(duration, 1.0)
    if frames:
        sysr = [s for s in sysr if play_t0 <= s["ts"] <= play_t1] or sysr

    res = {
        "meta": meta, "duration": round(duration, 1), "target_fps": target_fps,
        "play_seconds": round(play_s, 1), "play_start": round(play_t0, 1),
        "frame_source": ("PresentMon" if frames and frames[0]["type"] == "present"
                         else t("src.game_sdk") if frames else None),
        "fps": fps_stats([f["dt"] for f in frames]),
        "pauses": [{"ts": f["ts"], "dt": f["dt"]} for f in pauses],
        "findings": [],
    }
    res["cap"] = _detect_cap(frames)

    # ---------- tirones (hitches) ----------
    hitches = []
    dts = [f["dt"] for f in frames]
    for i in range(0, len(dts), SEG):
        seg = dts[max(0, i - SEG // 2): i + SEG]
        med = median(seg)
        thr = max(med * 2.0, med + 8.0)
        for j in range(i, min(i + SEG, len(dts))):
            if dts[j] > thr:
                hitches.append({"ts": frames[j]["ts"], "dt": dts[j], "median": round(med, 2)})
    ev_sorted = sorted(events + logs + marks, key=lambda e: e["ts"])
    ev_ts = [e["ts"] for e in ev_sorted]
    tol = 0.35 if res["frame_source"] == "PresentMon" else 0.08
    # lectura de disco del proceso alrededor de cada tirón (detecta streaming de assets sin SDK)
    io_s = [s for s in sysr if isinstance(s.get("io_read_mbs"), (int, float))]
    io_ts = [s["ts"] for s in io_s]
    io_med = median([s["io_read_mbs"] for s in io_s]) if io_s else 0
    io_thr = max(50.0, io_med * 5)
    cause = Counter()
    for h in hitches:
        h["io"] = 0.0
        if io_s:
            w = io_s[bisect.bisect_left(io_ts, h["ts"] - 1.2): bisect.bisect_right(io_ts, h["ts"] + 1.2)]
            h["io"] = max((s["io_read_mbs"] for s in w), default=0.0)
        lo = h["ts"] - h["dt"] / 1000 - tol
        hi = h["ts"] + tol
        near = ev_sorted[bisect.bisect_left(ev_ts, lo): bisect.bisect_right(ev_ts, hi)]
        h["near"] = [_ev_label(e) for e in near][:4]
        cats = {e.get("cat", "?") for e in near if e["type"] == "event"}
        if any(e["type"] == "log" and e.get("level") in ("error", "exception") for e in near):
            cats.add("error/excepción")
        if h["io"] >= io_thr:
            cats.add("streaming de disco")
            h["near"].append(t("an.disk_read", mb=f"{h['io']:.0f}"))
        for c in cats or {"sin evento asociado"}:
            cause[c] += 1
    res["hitches"] = sorted(hitches, key=lambda h: h["dt"], reverse=True)
    res["hitch_causes"] = cause.most_common()
    res["hitches_per_min"] = round(len(hitches) / (play_s / 60), 1)
    # tirones agrupados por minuto de juego: muestra si se concentran en una zona concreta
    res["hitches_by_min"] = sorted(Counter(int((h["ts"] - play_t0) // 60) for h in hitches).items())

    # ---------- series para gráficas ----------
    res["series_ft"] = [(f["ts"], f["dt"]) for f in all_frames]
    per_sec = Counter(int(f["ts"]) for f in all_frames)
    res["series_fps"] = sorted(per_sec.items())[1:-1] if len(per_sec) > 2 else sorted(per_sec.items())
    res["series_sys"] = sysr
    res["marks"] = [m for m in marks if m.get("src") not in ("presentmon",)]

    # ---------- sistema ----------
    sysd = {}
    for k in ("cpu", "cpu_proc", "hot_thread", "gpu", "gpu_proc", "ram_mb", "private_mb",
              "vram_mb", "threads", "handles", "io_read_mbs"):
        vals = [s.get(k) for s in sysr]
        sysd[k] = {"avg": _avg(vals), "max": _max(vals)}
    vt = [s.get("vram_total_mb") for s in sysr if s.get("vram_total_mb")]
    sysd["vram_total_mb"] = max(vt) if vt else None
    res["sys"] = sysd

    # fuga de memoria: regresión sobre RAM privada ignorando el primer 15% (carga inicial)
    # y el último 5% (cierre del juego, que libera memoria y falsea la pendiente)
    leak = {}
    for key in ("private_mb", "vram_mb", "handles", "threads"):
        pts = [(s["ts"], s[key]) for s in sysr if isinstance(s.get(key), (int, float))]
        pts = pts[int(len(pts) * 0.15): len(pts) - int(len(pts) * 0.05)]
        if len(pts) >= 20:
            slope, r2 = linreg([p[0] for p in pts], [p[1] for p in pts])
            leak[key] = {"per_min": round(slope * 60, 2), "r2": round(r2, 2),
                         "start": pts[0][1], "end": pts[-1][1]}
    # métricas del motor que crecen (nodos huérfanos, memoria gestionada...)
    for key in ("mem_mb", "orphans", "nodes", "objects_alive"):
        pts = [(f["ts"], f[key]) for f in sdkf if isinstance(f.get(key), (int, float))][::10]
        pts = pts[int(len(pts) * 0.15):]
        if len(pts) >= 20:
            slope, r2 = linreg([p[0] for p in pts], [p[1] for p in pts])
            leak["sdk_" + key] = {"per_min": round(slope * 60, 2), "r2": round(r2, 2),
                                  "start": pts[0][1], "end": pts[-1][1]}
    res["trends"] = leak

    # ---------- datos del motor (SDK) ----------
    extra_keys = Counter(k for f in sdkf for k, v in f.items()
                         if k not in ("ts", "type", "dt") and isinstance(v, (int, float)))
    res["engine"] = {k: {"avg": _avg([f.get(k) for f in sdkf]), "max": _max([f.get(k) for f in sdkf]),
                         "p95": pct(sorted(f[k] for f in sdkf if isinstance(f.get(k), (int, float))), 95)}
                     for k in extra_keys}
    if present:
        res["present_gpu"] = {"gpu_ms_avg": _avg([p.get("gpu_ms") for p in present]),
                              "cpu_ms_avg": _avg([p.get("cpu_ms") for p in present]),
                              "latency_avg": _avg([p.get("latency_ms") for p in present])}
    pm = [m for m in marks if m.get("name") == "present_mode" and m.get("sc", main_sc) == main_sc]
    res["swapchains"] = len(sc_counts)
    res["present_mode"] = pm[-1] if pm else None

    # ---------- eventos por categoría ----------
    cats = defaultdict(list)
    for e in events:
        cats[e.get("cat", "custom")].append(e)
    res["events"] = []
    for c, lst in sorted(cats.items(), key=lambda kv: -sum(e.get("ms") or 0 for e in kv[1])):
        ms = [e["ms"] for e in lst if isinstance(e.get("ms"), (int, float))]
        top = sorted((e for e in lst if isinstance(e.get("ms"), (int, float))), key=lambda e: -e["ms"])[:8]
        res["events"].append({"cat": c, "count": len(lst), "total_ms": round(sum(ms), 1),
                              "avg_ms": _avg(ms), "max_ms": _max(ms),
                              "top": [(e.get("name", "?"), round(e["ms"], 1), e["ts"]) for e in top]})

    # ---------- logs ----------
    lv = Counter(l.get("level", "info") for l in logs)
    msgs = Counter((l.get("level", "info"), str(l.get("msg", ""))[:300]) for l in logs
                   if l.get("level") in ("error", "exception", "warning", "assert"))
    first = {}
    for l in logs:
        first.setdefault((l.get("level", "info"), str(l.get("msg", ""))[:300]), l["ts"])
    res["logs"] = {"levels": dict(lv), "top": [(lvl, m, n, first[(lvl, m)]) for (lvl, m), n in msgs.most_common(25)]}

    res["findings"] = _findings(res, target_fps)
    return res


def _ev_label(e):
    if e["type"] == "event":
        ms = f" {e['ms']:.0f}ms" if isinstance(e.get("ms"), (int, float)) else ""
        return f"[{e.get('cat', '?')}] {e.get('name', '')}{ms}"
    if e["type"] == "log":
        return f"{e.get('level')}: {str(e.get('msg', ''))[:80]}"
    return f"▶ {e.get('name')}"


def _hw_findings(r, add):
    """Recomendaciones según el hardware real del equipo donde se grabó."""
    hw = r["meta"].get("hw") or {}
    if not hw:
        return
    fps = r["fps"]
    disp = hw.get("displays") or []
    prim = disp[0] if disp else None
    if prim and prim.get("max_hz") and prim["hz"] < prim["max_hz"]:
        add("warn", t("hw.hz.title", hz=prim["hz"], max=prim["max_hz"]), t("hw.hz.detail"), t("hw.hz.tip"))
    if prim and fps:
        if fps["fps_avg"] < prim["hz"] * 0.95 and fps["fps_avg"] > 40:
            add("info", t("hw.vrr.title", hz=prim["hz"], fps=fps["fps_avg"]), t("hw.vrr.detail"),
                t("hw.vrr.tip", low=f"{fps['low1']:.0f}"))
    mods = hw.get("ram_modules") or []
    spd = min((m["configured"] for m in mods if m.get("configured")), default=None)
    rated = [m["xmp"] for m in mods if m.get("xmp")]
    slowest = min(rated) if len(rated) == len(mods) and rated else None
    if spd and slowest and slowest > spd:
        add("warn", t("hw.xmp.title", spd=spd, rated=slowest),
            t("hw.xmp.detail", mods=", ".join(f"{m['gb']} GB {m['part']} ({m['xmp']})" for m in mods)),
            t("hw.xmp.tip", rated=slowest))
    elif spd and spd <= 2666:
        add("info", t("hw.ramslow.title", spd=spd), t("hw.ramslow.detail"), t("hw.ramslow.tip"))
    if len({m.get("gb") for m in mods}) > 1 or len({m.get("part") for m in mods}) > 1:
        add("info", t("hw.mixed.title"), t("hw.mixed.detail", sizes=", ".join(f"{m['gb']} GB" for m in mods)),
            t("hw.mixed.tip"))
    if hw.get("hags") is False:
        add("info", t("hw.hags.title"), t("hw.hags.detail"), t("hw.hags.tip"))
    vram = hw.get("vram_mb")
    vmax = r["sys"]["vram_mb"]["max"]
    if vram and vmax and vram <= 8192 and vmax > vram * 0.8:
        add("warn", t("hw.vram.title", gb=f"{vram / 1024:.0f}", mb=f"{vmax:.0f}"), t("hw.vram.detail"),
            t("hw.vram.tip"))


def _findings(r, target):
    F = []

    def add(sev, title, detail, tip):
        F.append({"sev": sev, "title": title, "detail": detail, "tip": tip})

    fps = r["fps"]
    if not fps:
        add("info", t("f.noframes.title"), t("f.noframes.detail"), t("f.noframes.tip"))
    else:
        cap = r.get("cap")
        if cap and cap["fps"] < target and fps["fps_avg"] >= cap["fps"] * 0.9:
            pass  # va por debajo del objetivo porque hay un límite puesto a propósito (se avisa aparte)
        elif fps["fps_avg"] < target * 0.95:
            add("bad" if fps["fps_avg"] < target * 0.75 else "warn",
                t("f.lowfps.title", fps=fps["fps_avg"], target=target),
                t("f.lowfps.detail", ft=fps["ft_avg"], target=target, budget=f"{1000 / target:.1f}"),
                t("f.lowfps.tip"))
        if fps["low1"] < fps["fps_avg"] * 0.6:
            add("warn", t("f.pacing.title"),
                t("f.pacing.detail", fps=fps["fps_avg"], low1=fps["low1"], low01=fps["low01"]), t("f.pacing.tip"))
        if r["hitches_per_min"] > 3:
            add("bad" if r["hitches_per_min"] > 15 else "warn",
                t("f.hitches.title", n=len(r["hitches"]), hpm=r["hitches_per_min"]),
                t("f.hitches.detail", max=fps["max"]), t("f.hitches.tip"))

    causes = dict(r["hitch_causes"])
    tot = max(len(r["hitches"]), 1)
    for c, n in causes.items():
        k = CAUSE_KEY.get(c)
        if k and k != "none" and n / tot >= 0.15:
            add("bad" if n / tot >= 0.4 else "warn", t(f"cause.{k}.title"),
                t("f.cause.detail", n=n, tot=tot, cause=cause_label(c)), t(f"cause.{k}.tip"))
    if causes.get("sin evento asociado", 0) / tot > 0.5 and len(r["hitches"]) > 5:
        add("info", t("f.noevent.title"), t("f.noevent.detail"), t("f.noevent.tip"))

    if r.get("pauses"):
        worst = max(p["dt"] for p in r["pauses"]) / 1000
        add("info", t("f.pauses.title", n=len(r["pauses"])), t("f.pauses.detail", worst=f"{worst:.1f}"),
            t("f.pauses.tip"))

    s = r["sys"]
    gpu = s["gpu_proc"]["avg"] if s["gpu_proc"]["avg"] is not None else s["gpu"]["avg"]
    hot = s["hot_thread"]["avg"]
    pg = r.get("present_gpu") or {}
    cap = r.get("cap")
    if cap:
        add("info", t("f.cap.title", fps=cap["fps"], share=f"{cap['share'] * 100:.0f}"), t("f.cap.detail"),
            t("f.cap.tip"))
    if cap and cap["share"] >= 0.5:
        pass  # con limitador la mayor parte del tiempo, no tiene sentido hablar de cuello de botella
    elif pg.get("gpu_ms_avg") and fps and pg["gpu_ms_avg"] > fps["ft_avg"] * 0.9:
        add("warn", t("f.gpuframe.title"), t("f.gpuframe.detail", gpu=pg["gpu_ms_avg"], ft=fps["ft_avg"]),
            t("f.gpuframe.tip"))
    elif gpu is not None and gpu >= 92:
        add("warn", t("f.gpu.title", gpu=gpu), t("f.gpu.detail"), t("f.gpu.tip"))
    elif hot is not None and hot >= 85 and (gpu is None or gpu < 80):
        add("warn", t("f.cpu.title", hot=hot), t("f.cpu.detail", gpu=gpu), t("f.cpu.tip"))

    vt, vmax = s.get("vram_total_mb"), s["vram_mb"]["max"]
    if vt and vmax and vmax > vt * 0.9:
        add("warn", t("f.vramfull.title"), t("f.vramfull.detail", used=f"{vmax:.0f}", total=f"{vt:.0f}"),
            t("f.vramfull.tip"))

    for key, label in (("private_mb", t("lbl.ram")), ("vram_mb", t("lbl.vram")), ("handles", t("lbl.handles")),
                       ("sdk_mem_mb", t("lbl.sdk_mem")), ("sdk_orphans", t("lbl.orphans"))):
        tr = r["trends"].get(key)
        if not tr:
            continue
        lim = {"handles": 50, "sdk_orphans": 5}.get(key, 8)
        if tr["per_min"] > lim and tr["r2"] > 0.6 and r.get("play_seconds", r["duration"]) >= 30:
            long_run = r.get("play_seconds", r["duration"]) >= 15 * 60
            add("bad" if long_run else "warn",
                t("f.leak.title_long" if long_run else "f.leak.title_short", label=label),
                t("f.leak.detail", rate=tr["per_min"], start=tr["start"], end=tr["end"], r2=tr["r2"]),
                t("f.leak.tip_long" if long_run else "f.leak.tip_short"))

    eng = r["engine"]
    dc = eng.get("draw") or eng.get("draw_calls")
    if dc and dc["avg"] and dc["avg"] > 2500:
        add("warn", t("f.draw.title", avg=f"{dc['avg']:.0f}", max=f"{dc['max']:.0f}"), t("f.draw.detail"),
            t("f.draw.tip"))
    sp = eng.get("setpass")
    if sp and sp["avg"] and sp["avg"] > 300:
        add("warn", t("f.setpass.title", avg=f"{sp['avg']:.0f}"), t("f.setpass.detail"), t("f.setpass.tip"))
    gc = eng.get("gc_kb")
    if gc and gc["avg"] and gc["avg"] > 1:
        add("warn", t("f.gcalloc.title", kb=f"{gc['avg']:.1f}"), t("f.gcalloc.detail"), t("f.gcalloc.tip"))
    tri = eng.get("tris") or eng.get("prims")
    if tri and tri["avg"] and tri["avg"] > 3_000_000:
        add("info", t("f.geom.title", m=f"{tri['avg'] / 1e6:.1f}"), "", t("f.geom.tip"))

    for ev in r["events"]:
        if ev["max_ms"] and ev["max_ms"] > 100 and ev["cat"] not in ("scene", "load"):
            name, ms, _ = ev["top"][0]
            add("warn", t("f.slowop.title", cat=ev["cat"], name=name, ms=ms),
                t("f.slowop.detail", n=ev["count"], total=ev["total_ms"], avg=ev["avg_ms"]), t("f.slowop.tip"))

    lv = r["logs"]["levels"]
    nerr = lv.get("error", 0) + lv.get("exception", 0)
    if nerr:
        add("bad", t("f.errors.title", n=nerr),
            t("f.errors.detail", d=sum(1 for x in r["logs"]["top"] if x[0] in ("error", "exception"))),
            t("f.errors.tip"))
    if lv.get("warning", 0) > 50:
        add("info", t("f.warnings.title", n=lv["warning"]), "", t("f.warnings.tip"))

    pm = r.get("present_mode")
    if pm and pm.get("present_mode") and "Independent Flip" not in pm["present_mode"]:
        add("info", t("f.pmode.title", mode=pm["present_mode"]), t("f.pmode.detail"), t("f.pmode.tip"))

    _hw_findings(r, add)

    order = {"bad": 0, "warn": 1, "info": 2}
    F.sort(key=lambda f: order[f["sev"]])
    if not F:
        add("ok", t("f.ok.title"), t("f.ok.detail"), "")
    return F
