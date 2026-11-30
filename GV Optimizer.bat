@echo off
rem Abre el launcher de GV Optimizer (ventana, sin consola)
cd /d "%~dp0"
py -c "import psutil" 2>nul || py -m pip install --user psutil
start "" pyw "%~dp0launcher.pyw"
