@echo off
REM Daily backup on Windows. Schedule with Task Scheduler (see DEPLOYMENT.md).
cd /d "%~dp0"
call .venv\Scripts\activate.bat
flask backup --keep 14
