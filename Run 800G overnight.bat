@echo off
rem Runs the end of an overnight 800G RMA test on the Arista 800G switch. It doesn't clear the counters, and allows FEC bins 0 to 5. Double-click this file to start it.

rem Run from this file's folder, so main.py finds the templates.
cd /d "%~dp0"

".venv\Scripts\python.exe" main.py 800G overnight
if errorlevel 1 (
    echo.
    echo The run stopped. The message above says why, and nothing was saved.
) else (
    echo.
    echo Done. The result is open in Excel.
)
echo.
pause
