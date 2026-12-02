@echo off
cd /d D:\space\ComfyUI
E:\dev\anaconda3\python.exe tools\shutdown_when_done.py %*
echo.
echo Watchdog exited. Press any key to close.
pause >nul
