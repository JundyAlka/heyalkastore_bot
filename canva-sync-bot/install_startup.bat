@echo off
title Pasang Canva Sync Bot ke Windows Startup
cd /d "%~dp0"

set "TARGET_DIR=%~dp0"
set "VBS_SCRIPT=%TARGET_DIR%StartCanvaSyncBot.vbs"
set "STARTUP_FOLDER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT=%STARTUP_FOLDER%\StartCanvaSyncBot.lnk"

echo ========================================================
echo   MEMASANG CANVA SYNC BOT KE WINDOWS STARTUP
echo ========================================================
echo Target Script : %VBS_SCRIPT%
echo Startup Folder: %STARTUP_FOLDER%
echo.

powershell -NoProfile -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$s = $ws.CreateShortcut('%SHORTCUT%'); " ^
  "$s.TargetPath = 'wscript.exe'; " ^
  "$s.Arguments = '\"%VBS_SCRIPT%\"'; " ^
  "$s.WorkingDirectory = '%TARGET_DIR%'; " ^
  "$s.Description = 'Heyalk Store Canva Pro Auto-Sync Bot'; " ^
  "$s.Save();"

if exist "%SHORTCUT%" (
    echo [OK] BERHASIL! Canva Sync Bot sekarang otomatis berjalan setiap kali PC dinyalakan.
    echo Lokasi Shortcut: %SHORTCUT%
) else (
    echo [ERROR] Gagal membuat shortcut di folder startup.
)

echo.
pause

