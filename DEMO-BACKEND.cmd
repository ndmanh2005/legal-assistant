@echo off
setlocal
title Phap Dien - Backend
cd /d "%~dp0legaltech-platform\backend"
set PYTHONUTF8=1
set LLM_PROVIDER=demo
if not exist ".venv\Scripts\python.exe" (
    echo Chua co moi truong Python. Xem DEMO.md de cai dat.
    pause
    exit /b 1
)
echo Backend: http://127.0.0.1:8000
echo Che do trich nguon. Nhan Ctrl+C de dung.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
