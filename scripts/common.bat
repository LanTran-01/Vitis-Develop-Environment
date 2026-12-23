@echo off
rem common.bat - locates portable Python inside tools\python. Not meant to be run directly.
for %%I in ("%~dp0..") do set "VDE_ROOT=%%~fI"
set "VDE_PYTHON=%VDE_ROOT%\tools\python\python.exe"
set "VDE_PY_DIR=%VDE_ROOT%\scripts\py"

if not exist "%VDE_PYTHON%" (
    echo ERROR: Portable tools not installed yet. Run setup.bat first. 1>&2
    exit /b 1
)
exit /b 0
