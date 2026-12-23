@echo off
rem One-time setup: downloads portable Python, Arm GCC (aarch64-none-elf), Ninja,
rem and Xilinx embeddedsw (xilinx_v2022.2) into tools\. Zero pre-installed tools required.
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" %*
exit /b %errorlevel%
