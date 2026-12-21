@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
where py >nul 2>nul && set PY=py -3.11
if not defined PY set PY=python
%PY% --version || (echo 请先安装 Python 3.11+ 并加入 PATH & pause & exit /b 1)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" || (echo 当前Python低于3.11，请升级后重试。 & pause & exit /b 1)
%PY% -m venv .jiuwen-venv
call .jiuwen-venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install workswarm
jiuwenswarm-init
 echo 安装完成。下一步运行 scripts\start_jiuwenswarm_windows.bat，并在JiuwenSwarm中配置模型。
pause
