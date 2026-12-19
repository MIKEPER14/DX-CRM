# Atualiza o DX-CRM no Windows: cópia de segurança, git pull e reconstrução.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
& "$PSScriptRoot\backup.ps1"
git pull --ff-only
docker compose up -d --build
Write-Host "Atualização concluída." -ForegroundColor Green
