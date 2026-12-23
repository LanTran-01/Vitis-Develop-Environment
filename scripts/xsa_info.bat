@echo off
rem Inspect the .xsa file in hw\ (processors, memory map, serial IPs, peripherals, IRQs).
setlocal
call "%~dp0common.bat" || exit /b 1
"%VDE_PYTHON%" "%VDE_PY_DIR%\xsa_info.py" %*
exit /b %errorlevel%
