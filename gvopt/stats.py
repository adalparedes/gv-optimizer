"""Utilidades estadísticas compartidas."""


def pct(sorted_vals, p):
    if not sorted_vals:
        return None
    i = min(len(sorted_vals) - 1, max(0, int(round(p / 100 * (len(sorted_vals) - 1)))))
    return sorted_vals[i]


def fps_stats(dts):
    """dts en ms. FPS medio ponderado por tiempo, 1% y 0.1% low (método percentil de frametime)."""
    dts = [d for d in dts if d and d > 0]
    if not dts:
        return {}
    s = sorted(dts)
    avg = sum(dts) / len(dts)
    return {
        "frames": len(dts),
        "fps_avg": round(1000 / avg, 1),
        "low1": round(1000 / pct(s, 99), 1),
        "low01": round(1000 / pct(s, 99.9), 1),
        "ft_avg": round(avg, 2),
        "p50": round(pct(s, 50), 2),
        "p95": round(pct(s, 95), 2),
        "p99": round(pct(s, 99), 2),
        "max": round(s[-1], 2),
    }


def linreg(xs, ys):
    """Devuelve (pendiente, r2)."""
    n = len(xs)
    if n < 3:
        return 0.0, 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0 or syy == 0:
        return 0.0, 0.0
    return sxy / sxx, (sxy * sxy) / (sxx * syy)
