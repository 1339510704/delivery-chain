@echo off
chcp 65001 >nul
setlocal
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if defined PY goto RUN
for /f "delims=" %%i in ('where python 2^>nul') do (
  echo %%i | findstr /i "WindowsApps" >nul
  if errorlevel 1 if not defined PY set "PY=%%i"
)
if defined PY goto RUN
where py >nul 2>nul
if not errorlevel 1 (
  cd /d "%~dp0src"
  py -3 -c "import flask" >nul 2>nul
  if errorlevel 1 py -3 -m pip install -r ..\requirements.txt
  start "" http://localhost:5000
  py -3 app.py
  pause
  exit /b 0
)
echo Python 3.10+ not found. Install Python first.
pause
exit /b 1
:RUN
cd /d "%~dp0src"
"%PY%" -c "import flask" >nul 2>nul
if errorlevel 1 "%PY%" -m pip install -r ..\requirements.txt
start "" http://localhost:5000
"%PY%" app.py
pause
