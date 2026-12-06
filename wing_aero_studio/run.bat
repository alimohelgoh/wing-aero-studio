@echo off
REM Run Wing Aero Studio from source (needs Python 3.10+ on PATH)
cd /d "%~dp0\.."
python -m pip install -r wing_aero_studio\requirements.txt --quiet
python -m wing_aero_studio.main
