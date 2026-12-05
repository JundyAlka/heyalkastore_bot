@echo off
title Hapus Canva Sync Bot dari Windows Startup
set "STARTUP_FOLDER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT=%STARTUP_FOLDER%\StartCanvaSyncBot.lnk"

echo ========================================================
echo   MENGHAPUS CANVA SYNC BOT DARI WINDOWS STARTUP
echo ========================================================
if exist "%SHORTCUT%" (
    del "%SHORTCUT%"
    echo [OK] Shortcut startup berhasil dihapus.
) else (
    echo [INFO] Shortcut tidak ditemukan di startup.
)
echo.
pause

