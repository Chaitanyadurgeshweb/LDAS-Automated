Loco Log Studio
Build: install Python 3.10+, double-click build.bat. It creates release\LocoLogStudio\ (a folder holding LocoLogStudio.exe plus Input, cache, logs, config).
Use: put loco folders in Input (or choose any main folder with the top-right button), then Auto Processing or Manual Analysis.
Output: SHM_Decoded and FAULTS_Decoded inside each loco folder; the ICFG/MCFG summary sheet in the main folder.
The app is offline: it makes no network connections and needs no admin rights.
Try without building: pip install -r requirements.txt ; python app.py
