@echo off
rem Analyze the .xsa in hw\, generate the ZynqMP Cortex-A53 standalone BSP, and build libxil.a.
setlocal
call "%~dp0common.bat" || exit /b 1
"%VDE_PYTHON%" "%VDE_PY_DIR%\bsp_gen.py" %*
exit /b %errorlevel%
