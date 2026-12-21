@echo off
chcp 65001 >nul
cd /d "%~dp0"
python scripts\pycheck.py >nul 2>nul
if not errorlevel 1 goto FOUND
py -3 scripts\pycheck.py >nul 2>nul
if errorlevel 1 goto NOPY
goto FOUNDPY
:NOPY
echo ??????? Python 3.11+??????? PATH?
pause
exit /b 1
:FOUNDPY
set "PY=py -3"
goto RUN
:FOUND
set "PY=python"
:RUN
echo ?????????...
start "DeliveryChain Server" cmd /k %PY% app\server.py
timeout /t 2 >nul
start http://127.0.0.1:8765
