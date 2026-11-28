@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Install Python 3.10 or newer from python.org first. & pause & exit /b 1)
python -m pip install -r requirements.txt pyinstaller
rem Folder build (not one-file): nothing is unpacked into %TEMP% at start-up, which is what security tools flag most often.
python -m PyInstaller --noconfirm --onedir --windowed --name LocoLogStudio --add-data "ui;ui" --add-data "shm_spec.json;." --add-data "faults_spec.json;." --add-data "cfg_spec.json;." app.py
if not exist dist\LocoLogStudio\LocoLogStudio.exe (echo Build failed. & pause & exit /b 1)
xcopy /e /i /y dist\LocoLogStudio release\LocoLogStudio >nul
mkdir release\LocoLogStudio\Input release\LocoLogStudio\cache release\LocoLogStudio\logs release\LocoLogStudio\config 2>nul
copy /y README.txt release\LocoLogStudio\ >nul
echo Ready: release\LocoLogStudio\LocoLogStudio.exe  (run it from a normal user folder; no admin rights needed)
start "" release\LocoLogStudio
pause
