# Contributing to GV Optimizer

Thanks for helping! Issues and pull requests are welcome in English or Spanish.

## Ways to help

- **Bug reports**: include your Windows version, your GPU, the game, and the session `.jsonl` if you can share it. It contains your hardware summary, so check it first.
- **Real-world cases**: add them to `gvopt/casos.json` with symptom, cause, fix, before/after numbers and at least one source link. Set `datos` honestly: `medido`, `declarado`, `anecdotico` or `sin_datos`. Every `senales` key must exist in the `senales` section.
- **Translations**: the interface lives in `gvopt/lang/<code>.json` and the cases in `gvopt/lang/casos_<code>.json`. Every language file must have the same keys.
- **Engine SDKs**: any language that can send JSON over UDP to `127.0.0.1:7777`. See `sdk/`.

## Development

```powershell
py -m pip install -r requirements.txt
py gvopt.py demo          # end-to-end test with a simulated game
py launcher.pyw           # launcher
```

Keep the only runtime dependency `psutil`, and keep everything local: no telemetry, no external servers.
