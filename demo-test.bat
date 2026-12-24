@echo off
rem Double-click: the order path on a Capital.com DEMO account. Asks for the API details and saves none of them.
cd /d "%~dp0"
python bestbot.py demo-test
pause
