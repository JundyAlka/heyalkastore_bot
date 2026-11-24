# ==============================================================================
# Dropship Bot - VPS Deployment & Management Script
# VPS: ubuntu@101.32.245.240
# ==============================================================================
param (
    [string]$Action = "status"
)

$SSH_KEY = "C:\Users\Acer\.ssh\id_vps_kasir"
$VPS_HOST = "ubuntu@101.32.245.240"
$REMOTE_DIR = "/home/ubuntu/dropship-bot"
$LOCAL_DIR = "$PSScriptRoot"

function Deploy-Bot {
    Write-Host "[1/4] Membuat arsip deployment..." -ForegroundColor Cyan
    Set-Location $LOCAL_DIR
    if (Test-Path "dropship_deploy.tar.gz") { Remove-Item "dropship_deploy.tar.gz" }
    
    tar --exclude=".venv" --exclude="__pycache__" --exclude="*.pyc" --exclude="*.log" --exclude="config/.env" -czf dropship_deploy.tar.gz bots config core dashboard scheduler userbot main.py requirements.txt README.md
    
    Write-Host "[2/4] Mengunggah ke VPS ($VPS_HOST)..." -ForegroundColor Cyan
    scp -i $SSH_KEY -o BatchMode=yes dropship_deploy.tar.gz "$VPS_HOST`:/home/ubuntu/dropship_deploy.tar.gz"
    
    Write-Host "[3/4] Mengekstrak dan update dependencies di VPS..." -ForegroundColor Cyan
    ssh -i $SSH_KEY -o BatchMode=yes $VPS_HOST "mkdir -p $REMOTE_DIR && tar -xzf /home/ubuntu/dropship_deploy.tar.gz -C $REMOTE_DIR && cd $REMOTE_DIR && ./.venv/bin/pip install -q -r requirements.txt && pm2 restart dropship-bot"
    
    Write-Host "[4/4] Selesai! Bot berhasil di-update dan di-restart di VPS." -ForegroundColor Green
    Remove-Item "dropship_deploy.tar.gz" -ErrorAction SilentlyContinue
}

function Show-Status {
    Write-Host "[INFO] Memeriksa status proses PM2 di VPS..." -ForegroundColor Cyan
    ssh -i $SSH_KEY -o BatchMode=yes $VPS_HOST "pm2 list"
}

function Show-Logs {
    Write-Host "[INFO] Menampilkan 40 baris log terakhir dari bot di VPS..." -ForegroundColor Cyan
    ssh -i $SSH_KEY -o BatchMode=yes $VPS_HOST "pm2 logs dropship-bot --lines 40 --nostream"
}

function Restart-Bot {
    Write-Host "[INFO] Me-restart bot di VPS..." -ForegroundColor Cyan
    ssh -i $SSH_KEY -o BatchMode=yes $VPS_HOST "pm2 restart dropship-bot && pm2 status dropship-bot"
}

function Stop-Bot {
    Write-Host "[INFO] Menghentikan bot di VPS..." -ForegroundColor Yellow
    ssh -i $SSH_KEY -o BatchMode=yes $VPS_HOST "pm2 stop dropship-bot"
}

switch ($Action.ToLower()) {
    "deploy"  { Deploy-Bot }
    "status"  { Show-Status }
    "logs"    { Show-Logs }
    "restart" { Restart-Bot }
    "stop"    { Stop-Bot }
    default   { Show-Status }
}
