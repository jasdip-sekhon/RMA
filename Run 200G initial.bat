@echo off
rem Runs a single 200G RMA test, or the start of a long one. It clears the counters. Double-click this file to start it.

rem Run from this file's folder, so main.py finds the templates.
cd /d "%~dp0"

".venv\Scripts\python.exe" main.py 200G initial
if errorlevel 1 (
    echo.
    echo The run stopped. The message above says why, and nothing was saved.
) else (
    echo.
    echo Done. The result is open in Excel. 
)
echo.
pause
