@echo off
rem Sets up this folder on a new PC, or after "git pull" changed requirements.txt.
rem It makes the .venv folder the Run files use, installs the packages and runs the tests.
rem Python 3.10 or later must be installed first, with "Add python.exe to PATH" ticked.

rem Run from this file's folder.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating .venv ...
    python -m venv .venv
    if errorlevel 1 goto failed
)

echo Installing packages ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo Running the tests ...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 goto failed

echo.
echo Setup is done. Double-click a Run file to start a test.
echo.
pause
exit /b 0

:failed
echo.
echo Setup stopped. The message above says why.
echo If it says Python was not found, install Python 3.10 or later and tick
echo "Add python.exe to PATH", then run this file again.
echo.
pause
exit /b 1
