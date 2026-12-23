@echo off
rem Delete the generated build\ folder (keeps tools\, hw\, src\, and config\).
setlocal
for %%I in ("%~dp0..") do set "VDE_ROOT=%%~fI"
if exist "%VDE_ROOT%\build" (
    echo ==^> Removing %VDE_ROOT%\build
    rmdir /s /q "%VDE_ROOT%\build"
) else (
    echo ==^> Nothing to clean (build\ does not exist)
)
exit /b 0
