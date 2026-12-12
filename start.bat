@echo off
rem Double-click to open the Stuck Candidates page. Keep this window open while you use it.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m stuck_candidates serve & goto :end)
where python >nul 2>nul && (python -m stuck_candidates serve & goto :end)
echo Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH" during install), then double-click start.bat again.
:end
pause
