@echo off
setlocal
cd /d "%~dp0"
set "PY=..\..\.venv-research\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -c "from cryptography.hazmat.primitives.ciphers.aead import AESGCM" >nul 2>&1
if errorlevel 1 (
  echo Please use the research environment or install Python and cryptography.
  pause
  exit /b 1
)
"%PY%" phone_link.py
if errorlevel 1 pause
