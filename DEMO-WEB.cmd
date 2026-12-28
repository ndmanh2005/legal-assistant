@echo off
setlocal
title Phap Dien - Website
for /d %%D in ("%LOCALAPPDATA%\Programs\node-v24.*-win-x64") do set "PATH=%%~fD;%PATH%"
set "PATH=%LOCALAPPDATA%\pnpm-tools;%PATH%"
cd /d "%~dp0legaltech-platform\frontend"
where pnpm.cmd >nul 2>&1
if errorlevel 1 (
    echo Chua tim thay pnpm. Xem DEMO.md de cai dat.
    pause
    exit /b 1
)
if not exist ".next\BUILD_ID" (
    call pnpm.cmd build
    if errorlevel 1 (
        pause
        exit /b 1
    )
)
echo Website: http://127.0.0.1:3000
echo Nhan Ctrl+C de dung.
call pnpm.cmd start
pause
