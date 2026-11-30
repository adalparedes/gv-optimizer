@echo off
rem Instala lo necesario para GV Optimizer: psutil y PresentMon (opcional, para FPS de cualquier juego).
rem Installs what GV Optimizer needs: psutil and PresentMon (optional, for FPS of any game).
cd /d "%~dp0"
where py >nul 2>nul || (echo Python no encontrado. Instala Python 3.10+ desde https://www.python.org/downloads/ & pause & exit /b 1)
py -m pip install --user -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\get_presentmon.ps1"
echo.
echo Listo. Abre "GV Optimizer (Admin).bat" para empezar.
pause
