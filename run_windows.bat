@echo off
cd /d "%~dp0"
python run.py %*
if errorlevel 1 exit /b 1
pause
