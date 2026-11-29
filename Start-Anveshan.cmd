@echo off
setlocal
pushd "%~dp0"
set "CASE=%~1"
if not defined CASE if exist "data\PS05_demo_data\01_bank_statements" set "CASE=data\PS05_demo_data"
if not defined CASE for %%Z in ("%USERPROFILE%\Downloads\PS05_demo_data*.zip") do if exist "%%~fZ" if not defined CASE set "CASE=%%~fZ"
if not defined CASE (
  echo Drag a PS05 ZIP onto Start-Anveshan.cmd, or extract it under data\PS05_demo_data.
  pause
  exit /b 2
)
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if defined ANVESHAN_PYTHON set "PYTHON=%ANVESHAN_PYTHON%"
"%PYTHON%" -c "import sys; assert sys.version_info >= (3,12)" >nul 2>&1
if errorlevel 1 (
  echo Python 3.12 or later is required. See README.md for setup.
  pause
  exit /b 2
)
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
"%PYTHON%" -c "import anveshan.server" >nul 2>&1
if errorlevel 1 (
  echo The selected Python does not have Anveshan's dependencies.
  echo Run python -m pip install -r requirements.txt or use the Codex Python as described in the quickstart.
  pause
  exit /b 2
)
echo Starting the full workspace. Open the local address printed when the server is ready.
"%PYTHON%" -m anveshan serve --input "%CASE%" --model models/synthetic.json %2 %3 %4 %5 %6 %7 %8 %9
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
popd
exit /b %RESULT%
