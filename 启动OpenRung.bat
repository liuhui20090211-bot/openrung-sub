@echo off
chcp 65001 >nul
title OpenRung Subscription - Close this window to stop
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

where py >nul 2>nul
if not errorlevel 1 (
  py -3 openrung_web.py %*
  goto :done
)

where python >nul 2>nul
if not errorlevel 1 (
  python openrung_web.py %*
  goto :done
)

echo Python 3.8+ was not found.
echo Install Python from https://www.python.org/ and try again.
pause
exit /b 1

:done
if errorlevel 1 pause
