@echo off
rem Double-click: one smallest order on the REAL Capital.com account, opened and closed. Saves no API details.
cd /d "%~dp0"
python bestbot.py live-test
pause
