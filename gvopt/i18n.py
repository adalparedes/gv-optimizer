"""Idiomas de GV Optimizer.

    from gvopt.i18n import t, get_lang, set_lang, LANGS
    t("btn.start")                       -> texto en el idioma activo
    t("procs.count", n=12)               -> con variables {n}
    set_lang("fr")                       -> cambia y guarda en gvopt_settings.json

Los textos están en gvopt/lang/<código>.json (un archivo por idioma, mismas claves).
Si falta una clave en un idioma se usa el inglés, luego el español y por último la propia clave.
Para añadir un idioma: copia en.json a <código>.json, tradúcelo y añádelo a LANGS.
"""
import json
import os
import sys

LANGS = {
    "es": "Español",
    "en": "English",
    "fr": "Français",
    "de": "Deutsch",
    "it": "Italiano",
    "pt": "Português",
    "ru": "Русский",
    "zh": "中文",
}
# idioma principal de Windows (LANGID & 0x3FF) -> código
_WIN_PRIMARY = {0x0A: "es", 0x09: "en", 0x0C: "fr", 0x07: "de", 0x10: "it", 0x16: "pt", 0x19: "ru", 0x04: "zh"}

LANG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang")
_FROZEN = getattr(sys, "frozen", False)
_BASE = os.path.dirname(sys.executable) if _FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS = os.path.join(_BASE, "gvopt_settings.json")

_cache = {}
_lang = None


def _load(code):
    if code not in _cache:
        try:
            with open(os.path.join(LANG_DIR, f"{code}.json"), encoding="utf-8") as f:
                _cache[code] = json.load(f)
        except (OSError, ValueError):
            _cache[code] = {}
    return _cache[code]


def _read_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def detect_system_lang():
    """Idioma de la interfaz de Windows si está soportado; si no, inglés."""
    try:
        import ctypes
        code = _WIN_PRIMARY.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF)
        if code:
            return code
    except Exception:
        pass
    try:
        import locale
        loc = (locale.getlocale()[0] or "").lower()
        for code in LANGS:
            if loc.startswith(code):
                return code
    except Exception:
        pass
    return "en"


def get_lang():
    global _lang
    if _lang is None:
        code = os.environ.get("GVOPT_LANG") or _read_settings().get("lang")
        _lang = code if code in LANGS else detect_system_lang()
    return _lang


def set_lang(code, save=True):
    global _lang
    if code not in LANGS:
        raise ValueError(f"idioma no soportado: {code}")
    _lang = code
    if save:
        s = _read_settings()
        s["lang"] = code
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False, indent=2)
        except OSError:
            pass  # carpeta de solo lectura: el idioma se aplica igual en esta ejecución


def has(key, code=None):
    return key in _load(code or get_lang())


def t(key, default=None, **kw):
    """Texto de `key` en el idioma activo. Devuelve listas tal cual (p. ej. consejos)."""
    val = None
    for code in (get_lang(), "en", "es"):
        val = _load(code).get(key)
        if val is not None:
            break
    if val is None:
        val = default if default is not None else key
    if kw and isinstance(val, str):
        try:
            val = val.format(**kw)
        except (KeyError, IndexError, ValueError):
            pass
    return val
