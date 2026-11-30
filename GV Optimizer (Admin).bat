@echo off
rem Abre el launcher como administrador (necesario para PresentMon y para juegos con anti-cheat)
cd /d "%~dp0"
powershell -NoProfile -Command "Start-Process pyw -ArgumentList '\"%~dp0launcher.pyw\"' -WorkingDirectory '%~dp0' -Verb RunAs"
