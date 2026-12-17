@echo off
rem Runs the 800G RMA test on the SONiC switch: a single test, or the start or end of a short one. SONiC never clears its counters. Double-click this file to start it.

rem Run from this file's folder, so main.py finds the templates.
cd /d "%~dp0"

".venv\Scripts\python.exe" main.py 800G-SONIC
if errorlevel 1 (
    echo.
    echo The run stopped. The message above says why, and nothing was saved.
) else (
    echo.
    echo Done. The result is open in Excel.
)
echo.
pause
