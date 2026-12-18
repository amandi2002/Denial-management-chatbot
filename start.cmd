@echo off
rem Starts the backend and the frontend. Works without changing the PowerShell script policy.
rem   start.cmd            start both
rem   start.cmd --restart  stop this app if it is already running, then start
rem   start.cmd --status   show what is running
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Virtual environment not found. Create it first:
  echo   py -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\dev.py" %*
