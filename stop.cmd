@echo off
rem Stops the backend and the frontend started by start.cmd.
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\dev.py" --stop
