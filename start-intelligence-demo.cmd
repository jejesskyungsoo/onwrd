@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo ONWRD memerlukan virtual environment .venv.
    exit /b 1
)
if not exist "frontend\dist\index.html" (
    call npm.cmd run build
    if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -m scripts.intelligence_demo %*
exit /b %ERRORLEVEL%
