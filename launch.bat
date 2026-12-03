@echo off
setlocal
REM freeMarkable launcher (Windows)
REM
REM Runs the app from a virtual environment in .venv next to this script, so
REM its packages do not touch your Python installation. Dependencies are
REM reinstalled only when requirements.txt changes.

title freeMarkable
echo freeMarkable
echo.

set "DIR=%~dp0"
set "RESOURCES_DIR=%DIR%resources"
set "VENV_DIR=%DIR%.venv"
set "VENV_PY=%DIR%.venv\Scripts\python.exe"
set "REQUIREMENTS=%DIR%resources\requirements.txt"
set "STAMP=%DIR%.venv\requirements.installed"
set "VERSION_CHECK=import sys; sys.exit(sys.version_info < (3, 8))"

if not exist "%RESOURCES_DIR%\main.py" goto :no_main

REM Find Python 3.8+: the py launcher first, then python on PATH.
set "PY="
py -3 -c "%VERSION_CHECK%" >nul 2>&1 && set "PY=py -3"
if defined PY goto :have_python
python -c "%VERSION_CHECK%" >nul 2>&1 && set "PY=python"
if defined PY goto :have_python
echo ERROR: Python 3.8 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick
echo "Add python.exe to PATH" in the installer.
goto :fail

:have_python
%PY% -c "import tkinter" >nul 2>&1
if errorlevel 1 goto :no_tk

REM Create the virtual environment, or recreate it if Python was upgraded or moved.
if not exist "%VENV_PY%" goto :make_venv
"%VENV_PY%" -c "import tkinter" >nul 2>&1 && goto :have_venv
echo The virtual environment in %VENV_DIR% no longer works; recreating it...
rmdir /s /q "%VENV_DIR%"
:make_venv
echo Creating virtual environment in %VENV_DIR%...
%PY% -m venv "%VENV_DIR%"
if errorlevel 1 goto :fail
:have_venv

REM Install dependencies when requirements.txt changed since the last install.
if not exist "%STAMP%" goto :install_deps
fc /b "%REQUIREMENTS%" "%STAMP%" >nul 2>&1
if not errorlevel 1 goto :run
:install_deps
echo Installing Python dependencies...
"%VENV_PY%" -m pip install --upgrade pip >nul
"%VENV_PY%" -m pip install -r "%REQUIREMENTS%"
if errorlevel 1 goto :deps_failed
copy /y "%REQUIREMENTS%" "%STAMP%" >nul
echo.

:run
cd /d "%RESOURCES_DIR%"
"%VENV_PY%" main.py %*
set "STATUS=%ERRORLEVEL%"
if "%STATUS%"=="0" exit /b 0
echo.
echo freeMarkable exited with an error (code %STATUS%).
pause
exit /b %STATUS%

:no_main
echo ERROR: %RESOURCES_DIR%\main.py not found.
echo Keep the resources folder next to this launcher.
goto :fail

:no_tk
echo ERROR: this Python has no Tk support (tkinter).
echo Run the Python installer again, choose Modify and tick "tcl/tk and IDLE".
goto :fail

:deps_failed
echo ERROR: could not install the dependencies.
goto :fail

:fail
echo.
pause
exit /b 1
