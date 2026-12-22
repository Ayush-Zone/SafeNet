@echo off
setlocal
cd /d "%~dp0"
set "PY=..\..\.venv-research\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" sheet_settings.py
if errorlevel 1 pause
