@echo off
setlocal
cd /d "%~dp0"
.venv\Scripts\python.exe -m scripts.evaluation_demo serve %*
exit /b %ERRORLEVEL%
