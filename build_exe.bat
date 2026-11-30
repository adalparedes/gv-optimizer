@echo off
rem Crea dist\GVOptimizer\GVOptimizer.exe (no necesita Python en el PC donde se use).
rem Descarga PyInstaller desde PyPI la primera vez.
cd /d "%~dp0"
py -m pip install --user pyinstaller psutil
py -m PyInstaller --noconfirm --windowed --name GVOptimizer --add-data "sdk;sdk" --add-data "gvopt\casos.json;gvopt" --add-data "gvopt\lang;gvopt\lang" launcher.pyw
if exist tools xcopy /e /i /y tools dist\GVOptimizer\tools >nul
echo.
echo Listo: dist\GVOptimizer\GVOptimizer.exe
pause
