@echo off
setlocal
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv )
call .venv\Scripts\activate
pip install -r requirements.txt pyinstaller pillow || goto :err
python assets\make_icon.py || goto :err
python -m unittest tests.test_core || goto :err
pyinstaller --noconfirm --clean --onefile --windowed --name MasterPickMonitor --icon assets\icon.ico --add-data "assets\icon.png;assets" --collect-all playwright main.py || goto :err
echo.
echo Xong: dist\MasterPickMonitor.exe
exit /b 0
:err
echo Build that bai.
exit /b 1
