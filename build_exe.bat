@echo off
rem Optional: builds dist\TB-TECH.exe (a launcher with the TB TECH icon). The exe still needs this folder next to it.
cd /d "%~dp0"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -m pip install --upgrade pyinstaller || exit /b 1
%PY% -m PyInstaller --noconfirm --onefile --name TB-TECH --icon assets\tbtech.ico launcher.py || exit /b 1
echo.
echo Built dist\TB-TECH.exe. Copy it into this folder (next to launcher.py) and double-click it.
pause
