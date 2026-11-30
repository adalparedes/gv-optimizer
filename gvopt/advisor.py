"""Asesor: cruza lo que mide GV Optimizer con casos reales (gvopt/casos.json) y sugiere arreglos.

Uso:
    from gvopt.advisor import diagnose_result, diagnose_live, load_kb
    d = diagnose_result(res)       # res = analyzer.analyze(...)  (sesión terminada)
    d = diagnose_live(payload)     # payload = live.live_payload(session)  (en vivo)
    d -> {"signals": [...], "cases": [...], "engine": "Unreal"|None}
Solo librería estándar.
"""
import json
import os

from .i18n import LANG_DIR, get_lang, t

KB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "casos.json")
# textos de cada caso que se traducen en gvopt/lang/casos_<código>.json ({id: {campo: texto}});
# "fuentes" es la lista de títulos de las fuentes, en el mismo orden que en casos.json
CASE_TEXT = ("juego", "motor", "api", "sintoma", "causa", "solucion", "antes_despues", "lecciones")
_BASE = None
_KB = {}


def _overlay(code):
    try:
        with open(os.path.join(LANG_DIR, f"casos_{code}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def load_kb(lang=None):
    """Base de casos en el idioma activo. casos.json está en español; cada campo que falte en
    casos_<idioma>.json se toma del inglés y, si tampoco está, del español."""
    global _BASE
    code = lang or get_lang()
    if code not in _KB:
        if _BASE is None:
            with open(KB_PATH, encoding="utf-8") as f:
                _BASE = json.load(f)
        if code == "es":
            _KB[code] = _BASE
        else:
            layers = ([_overlay("en")] if code != "en" else []) + [_overlay(code)]
            casos = []
            for c in _BASE["casos"]:
                c2 = dict(c)
                for ov in layers:
                    o = ov.get(c["id"]) or {}
                    c2.update({k: o[k] for k in CASE_TEXT if o.get(k)})
                    titles = o.get("fuentes")
                    if titles and len(titles) == len(c["fuentes"]):
                        c2["fuentes"] = [dict(f, titulo=tt) for f, tt in zip(c["fuentes"], titles)]
                casos.append(c2)
            _KB[code] = dict(_BASE, casos=casos)
    return _KB[code]


def engine_hint(process):
    """Adivina el motor por el nombre del proceso (solo pistas fiables)."""
    p = (process or "").lower()
    if p.endswith("-win64-shipping.exe") or p.endswith("-wingdk-shipping.exe"):
        return "Unreal"
    return None


def _sig(key, why, weight=1.0):
    return {"key": key, "why": why, "weight": weight}


def label(kind, value):
    """Etiqueta traducida de un campo de caso: kind = cat | diff | data."""
    return t(f"{kind}.{value}", default=str(value))


def signal_text(key):
    """Nombre, explicación y consejos de una señal en el idioma activo."""
    base = load_kb()["senales"].get(key, {})
    return {"nombre": t(f"sig.{key}.nombre", default=base.get("nombre", key)),
            "explica": t(f"sig.{key}.explica", default=base.get("explica", "")),
            "tu_puedes": t(f"sig.{key}.tips", default=base.get("tu_puedes", []))}


def _num(v):
    return v if isinstance(v, (int, float)) else None


# ---------------------------------------------------------------- señales desde una sesión terminada
def signals_from_result(res):
    S = []
    target = res.get("target_fps") or 60
    fps = res.get("fps") or {}
    s = res.get("sys") or {}
    cap = res.get("cap")

    def avg(k):
        return _num((s.get(k) or {}).get("avg"))

    def mx(k):
        return _num((s.get(k) or {}).get("max"))

    gpu = avg("gpu_proc") if avg("gpu_proc") is not None else avg("gpu")
    hot = avg("hot_thread")
    pg = res.get("present_gpu") or {}
    favg = _num(fps.get("fps_avg"))

    if cap:
        S.append(_sig("fps_limitado", t("why.cap", fps=cap["fps"], share=f"{cap['share'] * 100:.0f}"), 1.5))
    if favg and favg < target * 0.9 and not (cap and favg >= cap["fps"] * 0.9):
        S.append(_sig("fps_bajo", t("why.low_fps", fps=favg, target=target), 1.0 + min(1.0, (target - favg) / target)))

    gpu_bound = (pg.get("gpu_ms_avg") and fps.get("ft_avg") and pg["gpu_ms_avg"] > fps["ft_avg"] * 0.9) \
        or (gpu is not None and gpu >= 90)
    if gpu_bound and not (cap and cap["share"] >= 0.5):
        S.append(_sig("limite_gpu", t("why.gpu", gpu=f"{gpu:.0f}") if gpu is not None else t("why.gpu_frame"), 1.5))
    elif hot is not None and hot >= 85 and (gpu is None or gpu < 80) and not (cap and cap["share"] >= 0.5):
        if cap:
            S.append(_sig("limite_cpu", t("why.cpu_cap", hot=f"{hot:.0f}", gpu=f"{gpu or 0:.0f}"), 0.9))
        else:
            S.append(_sig("limite_cpu", t("why.cpu", hot=f"{hot:.0f}", gpu=f"{gpu or 0:.0f}"), 1.5))
    elif favg and favg < target * 0.9 and gpu is not None and gpu < 75 and not cap:
        S.append(_sig("limite_cpu", t("why.cpu_lowgpu", gpu=f"{gpu:.0f}"), 1.0))

    hpm = _num(res.get("hitches_per_min")) or 0
    low1 = _num(fps.get("low1"))
    if hpm > 3 or (low1 and favg and low1 < favg * 0.6):
        S.append(_sig("tirones", t("why.hitches", hpm=hpm, low1=low1, fps=favg), 1.0 + min(1.5, hpm / 15)))

    causes = dict(res.get("hitch_causes") or [])
    tot = max(len(res.get("hitches") or []), 1)
    if causes.get("shader", 0) / tot >= 0.15:
        S.append(_sig("tirones_shader", t("why.shader_ev", n=causes["shader"], tot=tot), 2.0))
    else:
        # sin SDK: tirones concentrados en los primeros minutos = caché de shaders llenándose
        bym = dict(res.get("hitches_by_min") or [])
        play_min = (res.get("play_seconds") or 0) / 60
        if len(res.get("hitches") or []) >= 10 and play_min >= 6:
            first = sum(n for m, n in bym.items() if m < 3) / 3
            rest = sum(n for m, n in bym.items() if m >= 3) / max(play_min - 3, 1)
            if first >= 2 * max(rest, 0.5):
                S.append(_sig("tirones_shader", t("why.shader_pattern", first=f"{first:.1f}", rest=f"{rest:.1f}"), 1.5))
    if causes.get("streaming de disco", 0) / tot >= 0.15:
        S.append(_sig("tirones_disco", t("why.disk", n=causes["streaming de disco"], tot=tot), 2.0))
    for c, k, lb in (("animation", "animacion", "animation"), ("gc", "gc", "gc"), ("error/excepción", "errores", "error")):
        if causes.get(c, 0) / tot >= 0.15:
            S.append(_sig(k, t("why.cause", n=causes[c], tot=tot, cause=t("cause.lbl." + lb)), 1.5))
    for c in ("asset", "load", "scene"):
        if causes.get(c, 0) / tot >= 0.15:
            S.append(_sig("tirones_disco", t("why.assets", n=causes[c], tot=tot), 1.5))
            break

    vt = s.get("vram_total_mb") or ((res.get("meta") or {}).get("hw") or {}).get("vram_mb")
    vmax = mx("vram_mb")
    if vt and vmax and vmax > vt * 0.85:
        S.append(_sig("vram_alta", t("why.vram", used=f"{vmax:.0f}", total=f"{vt:.0f}", pct=f"{vmax / vt * 100:.0f}"), 2.0))
    tr = res.get("trends") or {}
    if (tr.get("vram_mb") or {}).get("per_min", 0) > 8 and tr["vram_mb"].get("r2", 0) > 0.6:
        S.append(_sig("vram_crece", t("why.vram_grow", rate=tr["vram_mb"]["per_min"]), 1.2))
    if (tr.get("private_mb") or {}).get("per_min", 0) > 8 and tr["private_mb"].get("r2", 0) > 0.6:
        S.append(_sig("ram_crece", t("why.ram_grow", rate=tr["private_mb"]["per_min"]), 1.0))

    pauses = res.get("pauses") or []
    if pauses:
        worst = max(p["dt"] for p in pauses) / 1000
        if worst >= 5 or len(pauses) >= 3:
            S.append(_sig("carga_lenta", t("why.pauses", n=len(pauses), worst=f"{worst:.1f}"), 1.0))
    nerr = sum((res.get("logs") or {}).get("levels", {}).get(k, 0) for k in ("error", "exception"))
    if nerr and not any(x["key"] == "errores" for x in S):
        S.append(_sig("errores", t("why.errors", n=nerr), 0.8))
    return _dedupe(S)


# ---------------------------------------------------------------- señales en vivo (últimos segundos)
def signals_from_live(p, target=None):
    S = []
    target = target or (p.get("meta") or {}).get("target_fps") or 60
    fps, low1 = _num(p.get("fps")), _num(p.get("low1"))
    sysr = p.get("sys") or []
    last = sysr[-10:]

    def avg(k):
        v = [r[k] for r in last if isinstance(r.get(k), (int, float))]
        return sum(v) / len(v) if v else None

    gpu = avg("gpu_proc") if avg("gpu_proc") is not None else avg("gpu")
    hot = avg("hot_thread")
    if fps and fps < target * 0.9:
        S.append(_sig("fps_bajo", t("why.live_fps", fps=f"{fps:.0f}", target=target)))
    if gpu is not None and gpu >= 90:
        S.append(_sig("limite_gpu", t("why.live_gpu", gpu=f"{gpu:.0f}"), 1.5))
    elif hot is not None and hot >= 85 and (gpu is None or gpu < 80):
        S.append(_sig("limite_cpu", t("why.live_cpu", hot=f"{hot:.0f}", gpu=f"{gpu or 0:.0f}"), 1.5))
    if fps and low1 and low1 < fps * 0.6:
        S.append(_sig("tirones", t("why.live_hitch", low1=f"{low1:.0f}", fps=f"{fps:.0f}"), 1.5))
    io = [r.get("io_read_mbs") for r in sysr[-30:] if isinstance(r.get("io_read_mbs"), (int, float))]
    if io and max(io) >= 50 and fps and low1 and low1 < fps * 0.7:
        S.append(_sig("tirones_disco", t("why.live_disk", io=f"{max(io):.0f}"), 1.5))
    vr = [r for r in last if r.get("vram_mb")]
    if vr:
        vt = vr[-1].get("vram_total_mb") or ((p.get("meta") or {}).get("hw") or {}).get("vram_mb")
        if vt and vr[-1]["vram_mb"] > vt * 0.85:
            S.append(_sig("vram_alta", t("why.live_vram", used=f"{vr[-1]['vram_mb']:.0f}", total=f"{vt:.0f}"), 2.0))
    shader_ev = sum(1 for e in (p.get("events") or []) if e.get("cat") == "shader")
    if shader_ev >= 3:
        S.append(_sig("tirones_shader", t("why.live_shader", n=shader_ev), 1.5))
    return _dedupe(S)


def _dedupe(S):
    out = {}
    for s in S:
        if s["key"] not in out or s["weight"] > out[s["key"]]["weight"]:
            out[s["key"]] = s
    return sorted(out.values(), key=lambda s: -s["weight"])


# ---------------------------------------------------------------- casos y diagnóstico
def match_cases(signals, engine=None, limit=6):
    kb = load_kb()
    w = {s["key"]: s["weight"] for s in signals}
    scored = []
    for c in kb["casos"]:
        hit = [k for k in c["senales"] if k in w]
        if not hit:
            continue
        score = sum(w[k] for k in hit) / (len(c["senales"]) ** 0.5)  # premia casos específicos
        if engine and engine.lower() in (c.get("motor") or "").lower():
            score *= 1.3
        if c.get("datos") == "medido":
            score *= 1.1
        scored.append((score, hit, c))
    scored.sort(key=lambda t: -t[0])
    return [dict(c, _score=round(sc, 2), _match=hit) for sc, hit, c in scored[:limit]]


def _diagnose(signals, process=None):
    eng = engine_hint(process)
    for s in signals:
        s.update(signal_text(s["key"]))
    return {"signals": signals, "cases": match_cases(signals, eng), "engine": eng}


def diagnose_result(res):
    return _diagnose(signals_from_result(res), (res.get("meta") or {}).get("process"))


def diagnose_live(payload, target=None):
    return _diagnose(signals_from_live(payload, target), (payload.get("meta") or {}).get("process"))


def search(text="", categoria=None):
    t = text.lower().strip()
    out = []
    for c in load_kb()["casos"]:
        if categoria and c["categoria"] != categoria:
            continue
        blob = " ".join(str(c.get(k, "")) for k in ("juego", "motor", "sintoma", "causa", "solucion", "categoria")).lower()
        if not t or t in blob:
            out.append(c)
    return out


def text_report(d, max_cases=3):
    """Resumen corto en texto (para el log del launcher y la consola)."""
    L = []
    if not d["signals"]:
        return [t("adv.none")]
    if d.get("engine"):
        L.append(t("adv.engine", engine=d["engine"]))
    for s in d["signals"][:4]:
        L.append(f"[{s['nombre']}] {s['why']}")
        if s["tu_puedes"]:
            L.append("   → " + s["tu_puedes"][0])
    for c in d["cases"][:max_cases]:
        L.append(t("adv.similar", game=c["juego"], year=c["año"], fix=c["solucion"][:110]))
    return L
