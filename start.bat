@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo   Python not found.
  echo   Please install Python 3.9+ from https://www.python.org/downloads/
  echo   During setup, tick "Add Python to PATH".
  echo.
  pause
  exit /b 1
)
python start.py
pause
