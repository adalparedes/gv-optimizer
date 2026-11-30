<p align="center">
  <img src="docs/img/banner.png" alt="GV Optimizer — logger y debugger de rendimiento para videojuegos" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licencia: MIT" src="https://img.shields.io/badge/licencia-MIT-00ff9c?style=flat-square&labelColor=0a0e14"></a>
  <img alt="Windows 10/11" src="https://img.shields.io/badge/plataforma-Windows%2010%20%7C%2011-00e5ff?style=flat-square&labelColor=0a0e14">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-00b4ff?style=flat-square&labelColor=0a0e14">
  <img alt="8 idiomas" src="https://img.shields.io/badge/idiomas-8-c77dff?style=flat-square&labelColor=0a0e14">
  <img alt="Sin telemetría" src="https://img.shields.io/badge/telemetr%C3%ADa-ninguna-00ff9c?style=flat-square&labelColor=0a0e14">
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Español</b>
</p>

**GV Optimizer** registra cómo funciona de verdad un juego y explica cada problema que encuentra. Graba FPS,
frametimes, CPU, GPU, RAM, VRAM, disco, eventos del motor (compilación de shaders, carga de animaciones y assets) y
errores. Al terminar genera un reporte que señala cada tirón, encuentra el cuello de botella y sugiere arreglos
sacados de 33 casos documentados de juegos reales.

Sirve como **jugador**, para saber por qué tu juego da tirones y qué cambiar, y como **desarrollador**, para
encontrar el shader, el asset o la asignación de memoria detrás de cada tirón. Funciona con cualquier juego
DirectX, Vulkan u OpenGL sin tocarlo. Un SDK opcional para Unity, Godot, Unreal/C++ y Python añade detalle del motor.

<p align="center"><img src="docs/img/panel-live.png" alt="Panel en vivo" width="100%"></p>

## Funciones

| | |
|---|---|
| 🎯 **Cualquier juego, sin inyectar nada** | FPS y frametimes con Intel [PresentMon](https://github.com/GameTechDev/PresentMon) (ETW), más GPU %, VRAM, CPU y el hilo más cargado con los contadores de Windows. Funciona en AMD, NVIDIA e Intel. |
| 🔎 **Caza de tirones** | 1 % y 0.1 % low, percentiles, % de tartamudeo, varianza entre frames e histograma. Cada tirón se asocia con lo que pasó en ese momento: un shader, una carga de asset, una lectura de disco, un error. |
| ⚖️ **¿CPU o GPU?** | Usa el *GPU busy* y *CPU busy* de cada frame de PresentMon para saber si el límite es la GPU, la CPU o un limitador/VSync. |
| 🧠 **Arreglos de juegos reales** | 33 casos documentados (The Last of Us, Elden Ring, Cyberpunk 2077, Hogwarts Legacy, STALKER 2, PSO precaching de UE5…), cada uno con síntoma, causa, solución, antes/después y fuentes. Elige los que se parecen a tu sesión. |
| 🖥️ **Conoce tu hardware** | Detecta los Hz del monitor (el FPS objetivo), la VRAM, la velocidad de la RAM frente a su XMP, módulos mezclados y HAGS. |
| 📊 **Panel en vivo y reportes** | Panel en el navegador con marcas, reportes parciales y exportación CSV (columnas compatibles con CapFrameX). El reporte final es un HTML autocontenido. |
| 🧩 **SDK para motores** | Unity, Godot 4, Unreal/C++ y Python: draw calls, SetPass, triángulos, GC por frame, nodos huérfanos y el tiempo de cualquier operación que midas. |
| 🌐 **8 idiomas** | Español, English, Français, Deutsch, Italiano, Português, Русский, 中文: la interfaz, los reportes y los 33 casos. |

## Instalación

Requisitos: **Windows 10/11** y **Python 3.10+** de [python.org](https://www.python.org/downloads/). Marca *Add python.exe to PATH* al instalarlo.

1. Descarga el código: **Code → Download ZIP** y descomprímelo. O clónalo:
   ```powershell
   git clone https://github.com/adalparedes/gv-optimizer.git
   ```
2. Doble clic en **`Setup.bat`**. Instala `psutil` y descarga PresentMon del GitHub oficial de Intel, comprobando su firma digital.
3. Doble clic en **`GV Optimizer (Admin).bat`**. Hace falta administrador para PresentMon (FPS reales de cualquier juego).

> ¿Sin Python? Ejecuta `build_exe.bat` una vez para crear `dist\GVOptimizer\GVOptimizer.exe` con PyInstaller.
> Esa carpeta se puede copiar a cualquier PC con Windows.

Pruébalo primero con **Demo: juego simulado**: en 40 segundos tienes un reporte completo con tirones de shaders, una fuga de memoria y errores.

## Cómo se usa

<p align="center"><img src="docs/img/launcher.png" alt="Launcher" width="90%"></p>

| Pestaña | Cuándo usarla |
|---|---|
| **Juego en ejecución** | Todos los procesos con GPU %, CPU % y RAM. El juego suele ser el que más GPU usa. Doble clic para empezar. |
| **Lanzar un .exe** | GV Optimizer abre el juego y lo vigila. |
| **Esperar por nombre** | Escribes `MiJuego.exe`, pulsas Iniciar y lo abres desde Steam, Epic o GOG. Útil con launchers que reinician el juego. |

Pulsa **Iniciar**, juega y pulsa **Detener y generar reporte** (o cierra el juego). El reporte se abre solo.
Las sesiones se guardan en `sessions/`: un `.jsonl` con los datos crudos y un `.html` con el reporte.

**Consejos**

- Juega la misma ruta 5–10 minutos. Para fugas de memoria, graba 20–30 minutos.
- Pulsa `M` en el panel para marcar momentos ("entra a la ciudad", "pelea jefe"). Salen en los gráficos y en el reporte.
- Cambia **un** ajuste cada vez y compara los reportes.

## Panel en vivo

Mientras graba, el panel está en <http://127.0.0.1:7778> (solo local). Tiene cuatro pestañas:

- **En vivo**: indicadores, frametime con los tirones en rojo, FPS por segundo, uso, memoria, disco, cuello de botella, estadísticas, varianza e histograma.
- **Diagnóstico**: lo que se detecta en los últimos segundos, qué puedes hacer y casos reales parecidos.
- **Casos / Mejoras**: la biblioteca de casos con búsqueda.
- **Reportes**: reporte parcial sin parar de grabar, exportación CSV y sesiones anteriores.

Atajos: `M` añade una marca, `P` pausa los gráficos (la grabación sigue).

## El reporte

<p align="center"><img src="docs/img/report.png" alt="Reporte HTML" width="85%"></p>

- FPS medio, 1 % y 0.1 % low, percentiles y peor frame. Las pantallas de carga y el arranque se excluyen de las estadísticas.
- Tirones (frames de más del doble de la mediana local) y su causa probable: shaders, animaciones, assets, GC, disco o errores.
- Si el límite es la GPU, un hilo de CPU o un limitador de FPS.
- Fugas y crecimiento sostenido de RAM, VRAM, handles, memoria gestionada y nodos huérfanos.
- VRAM casi llena, exceso de draw calls o SetPass, basura por frame, operaciones de más de 100 ms y errores agrupados.
- Modo de presentación, monitor por debajo de sus Hz máximos, consejos de FreeSync/G-Sync, RAM por debajo de su XMP y HAGS desactivado.
- Casos reales parecidos con enlaces a sus fuentes.

## SDK para motores (opcional)

| Motor | Archivo | Integración |
|---|---|---|
| Unity | [`sdk/unity/GVOpt.cs`](sdk/unity/GVOpt.cs) | Añadir a un GameObject de la primera escena |
| Godot 4 | [`sdk/godot/gvopt.gd`](sdk/godot/gvopt.gd) | Autoload con nombre `GVOpt` |
| Unreal / C++ | [`sdk/cpp/gvopt.h`](sdk/cpp/gvopt.h) | Solo cabecera: `gvopt::init()` y `gvopt::frame(dt)` en el tick |
| Python (pygame…) | [`sdk/python/gvopt_client.py`](sdk/python/gvopt_client.py) | `gv.frame(dt_ms)` |

```csharp
using (GVOpt.Measure("asset", "Boss_Prefab")) { Instantiate(prefab); }
```
```cpp
{ GVOPT_SCOPE("shader", "PSO Water"); compilePSO(); }
```

El protocolo es JSON por UDP a `127.0.0.1:7777`, así que cualquier lenguaje puede enviar datos:
`{"t":"frame","dt":16.6}`, `{"t":"event","cat":"shader","name":"X","ms":40}`, `{"t":"log","level":"error","msg":"..."}`, `{"t":"mark","name":"nivel_2"}`.

## Línea de comandos

```powershell
py gvopt.py procs                                  # procesos activos
py gvopt.py monitor -p MiJuego.exe --stop-on-exit  # grabar un juego
py gvopt.py monitor                                # solo datos del SDK
py gvopt.py report sessions\archivo.jsonl          # rehacer un reporte
py gvopt.py demo                                   # juego simulado
```

Opciones útiles: `--target 144` (FPS objetivo; por defecto los Hz del monitor principal), `--duration 600`, `--no-presentmon`, `--no-web`.

## Idiomas

Se cambia con el selector 🌐 del launcher o del panel y se guarda en `gvopt_settings.json`. Sin ese archivo se usa
el idioma de Windows. También se puede forzar con `GVOPT_LANG=fr`. Los textos están en `gvopt/lang/<código>.json` y los
casos en `gvopt/lang/casos_<código>.json`. Para añadir un idioma, copia `en.json` y `casos_en.json`, tradúcelos y añade
el código a `LANGS` en `gvopt/i18n.py`.

## Privacidad y anti-cheat

- **Todo se queda en tu PC.** Sin telemetría ni cuentas. El panel y el SDK solo escuchan en `127.0.0.1`.
- **El único acceso a internet es `Setup.bat`**, que descarga PresentMon del GitHub de Intel. Nunca se ejecuta solo.
- **No inyecta nada en el juego ni lee su memoria.** Usa ETW (igual que PresentMon y CapFrameX) y contadores de Windows. Aun así, algunos anti-cheat no quieren herramientas al lado: revisa las reglas del juego para jugar online.
- **Las sesiones incluyen el resumen de tu hardware.** Revísalas antes de compartirlas.

## Problemas frecuentes

| Problema | Solución |
|---|---|
| FPS aparece `—` | PresentMon necesita administrador: usa `GV Optimizer (Admin).bat`. Comprueba que existe `tools\PresentMon-*.exe` (ejecuta `Setup.bat`). |
| El juego no sale en la lista | Puede que corra como administrador: reinicia GV Optimizer como administrador, o usa **Esperar por nombre**. |
| GPU % en 0 | Algunos drivers no dan contadores por proceso hasta que el juego dibuja algo. Espera unos segundos jugando. |
| "Puerto UDP ocupado" | Hay otro GV Optimizer abierto. Ciérralo o usa `--udp 7787 --web 7788`. |
| No se encuentra `py` | Instala Python de python.org marcando *Add to PATH*, o usa la versión `.exe`. |

## Próximas versiones

- **v0.2: biblioteca de resultados de la comunidad.** Compartir el resumen de una sesión con un clic (solo si quieres, sin datos personales) y ver, antes de grabar, qué encontraron y arreglaron otros jugadores con hardware parecido en el mismo juego.
- Comparar dos sesiones (antes/después) en un solo reporte.
- `.exe` listo para descargar en GitHub Releases.

## Contribuir

Se agradecen reportes de errores, casos reales nuevos, traducciones y SDKs para otros motores. Mira [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencia

[MIT](LICENSE). PresentMon es © Intel Corporation, también con licencia MIT. No se incluye en el repositorio: `Setup.bat` lo descarga de sus releases oficiales.
