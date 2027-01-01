@echo off
cd /d "%~dp0"
start "" /b "%~dp0engine\.venv\Scripts\pythonw.exe" -X utf8 "%~dp0zero_supervisor.py"
timeout /t 6 /nobreak >nul
start "" http://127.0.0.1:8780
