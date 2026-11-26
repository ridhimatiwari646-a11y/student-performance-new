@echo off
REM Starts Student Performance Analytics on Windows.
REM Double-click this file, or run it from Task Scheduler "At startup".
cd /d "%~dp0"
call .venv\Scripts\activate.bat
flask db upgrade
python serve.py
