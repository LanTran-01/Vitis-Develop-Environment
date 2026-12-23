@echo off
rem Compile all C/C++/Assembly files under src\ and link -> build\out\<app>.elf
rem Usage: scripts\build_app.bat [--clean] [-v]
setlocal
call "%~dp0common.bat" || exit /b 1
"%VDE_PYTHON%" "%VDE_PY_DIR%\build_app.py" %*
exit /b %errorlevel%
