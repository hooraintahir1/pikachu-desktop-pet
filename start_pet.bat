@echo off
REM Starts Pikachu without a terminal window. Put a SHORTCUT to this file in shell:startup.
REM It works from whatever folder this file lives in, so you can move the project around.
cd /d "%~dp0"

REM leave a footprint so we can tell whether Windows ran this file at login
echo %date% %time%  start_pet.bat ran >> "%~dp0startup_log.txt"

REM wait about 10 seconds so Windows has finished drawing the desktop and taskbar
ping -n 11 127.0.0.1 >nul

start "" pythonw "%~dp0pet.py"