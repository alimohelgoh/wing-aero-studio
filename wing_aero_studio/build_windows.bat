@echo off
REM Builds dist\WingAeroStudio\WingAeroStudio.exe. Needs Python 3.10+ on PATH.
setlocal
cd /d "%~dp0"
python -m venv .venv || (echo Python was not found & pause & exit /b 1)
call .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
cd ..
python -m wing_aero_studio.tests.validate_solver || (echo Solver check failed & pause & exit /b 1)
pyinstaller --noconfirm --clean --onedir --windowed --name WingAeroStudio ^
  --icon wing_aero_studio\icon.ico --collect-submodules wing_aero_studio --hidden-import PySide6.QtSvg ^
  --exclude-module tkinter --distpath wing_aero_studio\dist --workpath wing_aero_studio\build ^
  --specpath wing_aero_studio\build wing_aero_studio\launcher.py
pause
endlocal
