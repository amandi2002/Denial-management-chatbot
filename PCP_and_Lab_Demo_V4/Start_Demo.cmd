@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
 echo Place this folder beside start.cmd in the configured chatbot repository.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" "PCP_and_Lab_Demo_V4\demo.py" %*
if errorlevel 1 pause
