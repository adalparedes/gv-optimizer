<p align="center">
  <img src="docs/img/banner.png" alt="GV Optimizer — game performance logger and debugger" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-00ff9c?style=flat-square&labelColor=0a0e14"></a>
  <img alt="Windows 10/11" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-00e5ff?style=flat-square&labelColor=0a0e14">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-00b4ff?style=flat-square&labelColor=0a0e14">
  <img alt="8 languages" src="https://img.shields.io/badge/languages-8-c77dff?style=flat-square&labelColor=0a0e14">
  <img alt="No telemetry" src="https://img.shields.io/badge/telemetry-none-00ff9c?style=flat-square&labelColor=0a0e14">
</p>

<p align="center">
  <b>English</b> · <a href="README.es.md">Español</a>
</p>

**GV Optimizer** records how a game really runs and explains each problem it finds. It logs FPS, frametimes, CPU,
GPU, RAM, VRAM, disk I/O, engine events (shader compiles, animation and asset loads) and errors. At the end it
writes a report that points at every stutter, finds the bottleneck and suggests fixes, taken from 33 documented
cases in real games.

You can use it as a **player** to find out why your game stutters and what to change, or as a **developer** to
find the shader, asset or allocation behind each hitch. It works on any DirectX, Vulkan or OpenGL game without
touching it. An optional SDK for Unity, Godot, Unreal/C++ and Python adds engine-level detail.

<p align="center"><img src="docs/img/panel-live.png" alt="Live panel" width="100%"></p>

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [How to use it](#how-to-use-it)
- [Live panel](#live-panel)
- [The report](#the-report)
- [Engine SDK (optional)](#engine-sdk-optional)
- [Command line](#command-line)
- [Languages](#languages)
- [Privacy and anti-cheat](#privacy-and-anti-cheat)
- [Troubleshooting](#troubleshooting)
- [How it works](#how-it-works)
- [Contributing](#contributing) · [License](#license) · [Credits](#credits)

## Features

| | |
|---|---|
| 🎯 **Any game, no injection** | FPS and frametimes from Intel [PresentMon](https://github.com/GameTechDev/PresentMon) (ETW), plus GPU %, VRAM, CPU and the busiest thread from Windows counters. Works on AMD, NVIDIA and Intel. |
| 🔎 **Stutter hunting** | 1 % and 0.1 % lows, percentiles, stutter %, frame-to-frame variance and a histogram. Every hitch is matched with what happened at that moment: a shader compile, an asset load, a disk read, an error. |
| ⚖️ **CPU or GPU?** | Uses PresentMon's *GPU busy* and *CPU busy* per frame to tell whether you're GPU-bound, CPU-bound or capped by a limiter or VSync. |
| 🧠 **Fixes from real games** | 33 documented cases (The Last of Us, Elden Ring, Cyberpunk 2077, Hogwarts Legacy, STALKER 2, UE5 PSO precaching…), each with symptom, cause, fix, before/after and sources. It picks the ones that match your session. |
| 🖥️ **Hardware-aware** | Detects your monitor's refresh rate (the FPS target), VRAM, RAM speed versus its XMP rating, mixed RAM sticks and HAGS. |
| 📊 **Live panel and reports** | Live browser dashboard with markers, partial reports and CSV export (CapFrameX-compatible columns). The final report is a self-contained HTML file. |
| 🧩 **Engine SDK** | Unity, Godot 4, Unreal/C++ and Python: draw calls, SetPass, triangles, GC per frame, orphan nodes, and timing for any operation you wrap. |
| 🌐 **8 languages** | English, Español, Français, Deutsch, Italiano, Português, Русский, 中文: the interface, the reports and all 33 cases. |

## Quick start

Requirements: **Windows 10/11** and **Python 3.10+** from [python.org](https://www.python.org/downloads/). Tick *Add python.exe to PATH* when you install it.

1. Download the code: **Code → Download ZIP** and extract it. Or clone it:
   ```powershell
   git clone https://github.com/adalparedes/gv-optimizer.git
   ```
2. Double-click **`Setup.bat`**. It installs `psutil` and downloads PresentMon from Intel's official GitHub, then checks its digital signature.
3. Double-click **`GV Optimizer (Admin).bat`**. Administrator rights are needed for PresentMon (real FPS of any game).

> Don't want Python? Run `build_exe.bat` once to build `dist\GVOptimizer\GVOptimizer.exe` with PyInstaller.
> That folder can be copied to any Windows PC.

Try it first with **Demo: simulated game**. In 40 seconds you get a full report with shader stutters, a memory leak and errors.

## How to use it

<p align="center"><img src="docs/img/launcher.png" alt="Launcher" width="90%"></p>

You can pick the game in three ways:

| Tab | When to use it |
|---|---|
| **Running game** | Every process with GPU %, CPU % and RAM. The game is usually the one using the most GPU. Double-click it. |
| **Launch an .exe** | GV Optimizer starts the game itself and watches it. |
| **Wait by name** | Type `MyGame.exe`, press Start, then launch it from Steam, Epic or GOG. Useful for launchers that restart the game. |

Press **Start monitoring**, play, then press **Stop and build report** (or just close the game). The report opens by itself.
All sessions are saved in `sessions/`: a `.jsonl` file with the raw data and an `.html` file with the report.

**Tips for useful data**

- Play the same route for 5–10 minutes. For memory leaks, record 20–30 minutes.
- Press `M` in the live panel to mark moments ("enters city", "boss fight"). They show up in the charts and the report.
- Change **one** setting at a time and compare the reports.

## Live panel

While it's recording, the panel runs at <http://127.0.0.1:7778> (local only). It has four tabs:

- **Live**:
  - FPS, 1 % / 0.1 % low, p99 frametime, CPU and busiest thread, GPU, VRAM, RAM, render latency and errors.
  - A frametime chart with hitches marked in red, plus FPS per second, usage, memory and disk charts.
  - The bottleneck bar, window and whole-session statistics, variance and a histogram.
- **Diagnosis**: the problems detected in the last few seconds, what you can do, and real cases that match.
- **Cases / Fixes**: the searchable case library.
- **Reports**:
  - Build a partial report without stopping the recording.
  - Export frametimes to CSV (PresentMon columns, opens in CapFrameX or Excel).
  - Browse past sessions.

Shortcuts: `M` adds a marker, `P` pauses the charts (recording continues).

## The report

<p align="center"><img src="docs/img/report.png" alt="HTML report" width="85%"></p>

The report covers:

- Average FPS, 1 % and 0.1 % lows, frametime percentiles and the worst frame.
- Loading screens and the startup phase, which are left out of the stats.
- Hitches (frames longer than 2× the local median) and their likely cause: shaders, animations, assets, GC, disk streaming or errors.
- Whether the GPU, a single CPU thread or a frame limiter is the bottleneck.
- Memory leaks and sustained growth in RAM, VRAM, handles, managed memory and orphan nodes.
- VRAM close to full, too many draw calls or SetPass calls, and garbage per frame.
- Operations slower than 100 ms, and errors grouped by message.
- Present mode (independent flip or composed), monitor Hz below its maximum, FreeSync/G-Sync tips, RAM below its XMP speed, and HAGS off.
- Matching real-world cases, with links to their sources.

## Engine SDK (optional)

If you make the game, the SDK sends engine data to GV Optimizer over local UDP (`127.0.0.1:7777`):

| Engine | File | Setup |
|---|---|---|
| Unity | [`sdk/unity/GVOpt.cs`](sdk/unity/GVOpt.cs) | Add it to a GameObject in the first scene |
| Godot 4 | [`sdk/godot/gvopt.gd`](sdk/godot/gvopt.gd) | Autoload named `GVOpt` |
| Unreal / C++ | [`sdk/cpp/gvopt.h`](sdk/cpp/gvopt.h) | Header-only: `gvopt::init()` and `gvopt::frame(dt)` in your tick |
| Python (pygame…) | [`sdk/python/gvopt_client.py`](sdk/python/gvopt_client.py) | `gv.frame(dt_ms)` |

```csharp
using (GVOpt.Measure("asset", "Boss_Prefab")) { Instantiate(prefab); }
GVOpt.WarmupShaders(variants);
```
```gdscript
GVOpt.measure("animation", "boss_attack", func(): anim = load("res://anims/boss_attack.res"))
```
```cpp
{ GVOPT_SCOPE("shader", "PSO Water"); compilePSO(); }
```

The protocol is plain JSON over UDP, so any language can send data:

```json
{"t":"frame","dt":16.6}
{"t":"event","cat":"shader","name":"Water_PBR","ms":40}
{"t":"log","level":"error","msg":"NullReferenceException ..."}
{"t":"mark","name":"level_2"}
```

## Command line

```powershell
py gvopt.py procs                                  # list running processes
py gvopt.py monitor -p MyGame.exe --stop-on-exit   # record a game
py gvopt.py monitor                                # SDK data only
py gvopt.py report sessions\file.jsonl             # rebuild a report
py gvopt.py demo                                   # simulated game
```

Useful options: `--target 144` sets the FPS target (default: your main monitor's Hz), `--duration 600` records for 10 minutes, and `--no-presentmon` and `--no-web` turn those parts off.

## Languages

English, Español, Français, Deutsch, Italiano, Português, Русский and 中文.

- **Changing it:** use the 🌐 selector in the launcher or the panel. The choice is saved in `gvopt_settings.json`. Without that file it follows the Windows language. You can also force one with `GVOPT_LANG=fr`.
- **Where the texts live:** the interface in `gvopt/lang/<code>.json`, the cases in `gvopt/lang/casos_<code>.json`.
- **Adding a language:** copy `en.json` and `casos_en.json`, translate them, and add the code to `LANGS` in `gvopt/i18n.py`.

## Privacy and anti-cheat

- **Everything stays on your PC.** There's no telemetry and no account. The panel and the SDK only listen on `127.0.0.1`.
- **The only network access is `Setup.bat`**, which downloads PresentMon from Intel's GitHub. It never runs on its own.
- **It doesn't inject anything into the game and doesn't read its memory.** It uses ETW (the same as PresentMon and CapFrameX) and Windows performance counters. Some anti-cheats still dislike any tool running alongside, so check your game's rules for online play.
- **Session files contain your hardware summary.** Check them before sharing.

## Troubleshooting

| Problem | Fix |
|---|---|
| FPS shows `—` | PresentMon needs administrator rights: use `GV Optimizer (Admin).bat`. Check that `tools\PresentMon-*.exe` exists (run `Setup.bat`). |
| The game isn't in the list | It may run as administrator: restart GV Optimizer as administrator. Or use **Wait by name**. |
| GPU % is 0 | Some drivers don't expose per-process counters until the game renders something. Wait a few seconds into gameplay. |
| "UDP port busy" | Another GV Optimizer is running. Close it or use `--udp 7787 --web 7788`. |
| `py` not found | Install Python from python.org and tick *Add to PATH*, or use the `.exe` build. |

## How it works

```
                ┌──────────────┐  ETW   ┌──────────────┐
  game.exe ───▶ │  PresentMon  │ ─────▶ │              │
     │          └──────────────┘        │              │      sessions/*.jsonl
     │  PDH / psutil (CPU, GPU, VRAM)   │   Session    │ ───▶ analyzer ─▶ report.html
     ├────────────────────────────────▶ │   (JSONL)    │                 + advisor (33 cases)
     │  SDK  ── UDP 127.0.0.1:7777 ───▶ │              │
                                        └──────┬───────┘
                                               └─▶ live panel  http://127.0.0.1:7778
```

| Module | Role |
|---|---|
| `gvopt/presentmon.py` | Runs PresentMon and reads each frame (frametime, GPU/CPU busy, latency, swap chain) |
| `gvopt/collector.py`, `pdh.py` | CPU, busiest thread, RAM, handles, disk I/O, GPU engine usage and VRAM per process |
| `gvopt/hardware.py` | Monitors and refresh rate, CPU, GPU, RAM sticks and XMP speed, HAGS |
| `gvopt/analyzer.py` | Play window, lows, hitches and their causes, bottleneck, leaks, frame-limiter detection |
| `gvopt/advisor.py` | Turns measurements into signals and matches them with the cases in `casos.json` |
| `gvopt/live.py` | Live panel: HTTP server and dashboard, standard library only |
| `gvopt/report.py` | Self-contained HTML report |
| `launcher.pyw` | Tkinter launcher |

The only dependency is `psutil`.

## Roadmap

- **v0.2: community results library.** Share a session summary with one click (opt-in, no personal data), and see what other players with similar hardware found and fixed in the same game before you record.
- Before/after comparison of two sessions in one report.
- Ready-made `.exe` in GitHub Releases.

## Contributing

Bug reports, new real-world cases, translations and SDKs for other engines are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). PresentMon is © Intel Corporation, also MIT-licensed. It isn't included in this repository: `Setup.bat` downloads it from its official releases.

## Credits

- [Intel PresentMon](https://github.com/GameTechDev/PresentMon) for frame timing.
- Inspired by [CapFrameX](https://github.com/CXWorld/CapFrameX) and MSI Afterburner.
- The real-world cases cite their own sources: patch notes, Digital Foundry, the tech press and engine blogs.
