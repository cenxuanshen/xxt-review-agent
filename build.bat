@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo   Python not found. Install Python 3.9+ first:
  echo   https://www.python.org/downloads/
  echo.
  pause
  exit /b 1
)
python build.py
pause
