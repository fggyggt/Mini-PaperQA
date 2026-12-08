@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "reader.pyw"
    exit /b
)
echo The project virtual environment is missing. Install the project requirements first.
pause
