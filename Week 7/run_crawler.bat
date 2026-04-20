@echo off
chcp 65001 > nul
set PYTHONIOENCODING=utf-8
cd /d "C:\Users\Lenovo\Downloads\Week 7\Week 7"
"C:\Users\Lenovo\Downloads\Week 7\Week 7\.venv\Scripts\python.exe" autocrawling.py >> cron.log 2>&1
echo Crawler selesai: %date% %time% >> cron.log