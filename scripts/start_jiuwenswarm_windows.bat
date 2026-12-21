@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
if exist .jiuwen-venv\Scripts\activate.bat call .jiuwen-venv\Scripts\activate.bat
where jiuwenswarm-start >nul 2>nul || (echo 未检测到JiuwenSwarm，请先运行安装脚本。 & pause & exit /b 1)
jiuwenswarm-start
