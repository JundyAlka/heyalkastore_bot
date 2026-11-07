@echo off
chcp 65001 >nul
title Dropship Bot Controller - Heyalk Store
cd /d "%~dp0"

:menu
cls
echo ============================================================
echo   🤖 TELEGRAM DROPSHIP BOT CONTROLLER — HEYALK STORE
echo   VPS: 101.32.245.240  ^|  Web: http://101.32.245.240
echo ============================================================
echo.
echo  --- VPS MANAGEMENT (Cloud 24/7) ---
echo  [1] Cek Status Bot di VPS (PM2)
echo  [2] Lihat Live Logs Bot di VPS
echo  [3] Restart Bot di VPS
echo  [4] Deploy / Sinkronisasi Kode & Token ke VPS
echo  [5] Buka Web Dashboard di Browser (http://101.32.245.240)
echo.
echo  --- LOCAL TESTING ---
echo  [6] Jalankan Bot di Laptop (Local Mode)
echo  [7] Jalankan Web Dashboard Saja di Laptop (http://localhost:8080)
echo  [8] Jalankan Self-Test Sistem
echo  [9] Edit File Konfigurasi (config\.env)
echo.
echo  [0] Keluar
echo ============================================================
set /p choice="Pilih opsi [0-9]: "

if "%choice%"=="1" goto vps_status
if "%choice%"=="2" goto vps_logs
if "%choice%"=="3" goto vps_restart
if "%choice%"=="4" goto vps_deploy
if "%choice%"=="5" goto open_web
if "%choice%"=="6" goto run_local
if "%choice%"=="7" goto run_dashboard
if "%choice%"=="8" goto run_test
if "%choice%"=="9" goto edit_env
if "%choice%"=="0" goto exit
goto menu

:vps_status
cls
powershell -NoProfile -ExecutionPolicy Bypass -File .\vps_sync.ps1 -Action status
echo.
pause
goto menu

:vps_logs
cls
powershell -NoProfile -ExecutionPolicy Bypass -File .\vps_sync.ps1 -Action logs
echo.
pause
goto menu

:vps_restart
cls
powershell -NoProfile -ExecutionPolicy Bypass -File .\vps_sync.ps1 -Action restart
echo.
pause
goto menu

:vps_deploy
cls
powershell -NoProfile -ExecutionPolicy Bypass -File .\vps_sync.ps1 -Action deploy
echo.
pause
goto menu

:open_web
start http://101.32.245.240/
goto menu

:run_local
cls
echo [PERINGATAN] Bot sedang berjalan di VPS!
echo Jika ingin menjalankan di laptop, matikan bot di VPS dulu (opsi 3/stop)
echo agar tidak terjadi konflik getUpdates Telegram.
echo.
set /p confirm="Tetap jalankan di laptop? (y/n): "
if /i not "%confirm%"=="y" goto menu
cls
echo [INFO] Menjalankan bot di laptop...
.\.venv\Scripts\python.exe main.py
pause
goto menu

:run_dashboard
cls
echo [INFO] Menjalankan Web Dashboard pada http://localhost:8080 ...
.\.venv\Scripts\python.exe main.py --dashboard-only
pause
goto menu

:run_test
cls
echo [INFO] Menjalankan System Self-Test...
.\.venv\Scripts\python.exe main.py --test
echo.
pause
goto menu

:edit_env
notepad "config\.env"
goto menu

:exit
exit /b 0
