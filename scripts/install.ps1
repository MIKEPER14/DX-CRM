# DX-CRM — Instalador para Windows 11 (PowerShell)
# Uso: na pasta do projeto, executar:  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
# Opcional: -Demo para criar o ambiente de demonstração.
param([switch]$Demo)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function New-Secret([int]$bytes = 32) {
    $b = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return ([Convert]::ToBase64String($b) -replace '[+/=]', '')
}

Write-Host "== DX-CRM: verificação de requisitos ==" -ForegroundColor DarkYellow
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker Desktop não encontrado. Instale-o em https://www.docker.com/products/docker-desktop/ e volte a executar."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { Write-Error "O Docker Desktop não está a correr. Abra-o e aguarde que fique pronto." }

if (-not (Test-Path ".env")) {
    Write-Host "A criar .env com segredos aleatórios..."
    $env_content = Get-Content ".env.example" -Raw
    $adminPw = "Dx" + (New-Secret 9) + "9a"
    $demoPw = "Demo" + (New-Secret 6) + "1a"
    $email = Read-Host "Email do Super Administrador (ex.: admin@suaempresa.pt)"
    $env_content = $env_content `
        -replace "POSTGRES_PASSWORD=altere-me", ("POSTGRES_PASSWORD=" + (New-Secret)) `
        -replace "APP_DB_PASSWORD=altere-me", ("APP_DB_PASSWORD=" + (New-Secret)) `
        -replace "SECRET_KEY=.*", ("SECRET_KEY=" + (New-Secret 48)) `
        -replace "ENCRYPTION_KEY=.*", ("ENCRYPTION_KEY=" + (New-Secret 48)) `
        -replace "SUPERADMIN_EMAIL=.*", ("SUPERADMIN_EMAIL=" + $email) `
        -replace "SUPERADMIN_PASSWORD=", ("SUPERADMIN_PASSWORD=" + $adminPw) `
        -replace "DEMO_PASSWORD=", ("DEMO_PASSWORD=" + $demoPw)
    if ($Demo) { $env_content = $env_content -replace "SEED_DEMO=false", "SEED_DEMO=true" }
    Set-Content -Path ".env" -Value $env_content -NoNewline -Encoding UTF8
    Write-Host ""
    Write-Host "Guarde estes dados num gestor de palavras-passe:" -ForegroundColor Yellow
    Write-Host "  Super Administrador: $email / $adminPw"
    Write-Host "  Utilizadores de demonstração: palavra-passe $demoPw"
    Write-Host ""
} else {
    Write-Host ".env já existe: mantido sem alterações."
}

Write-Host "== A construir e iniciar os serviços ==" -ForegroundColor DarkYellow
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Write-Error "Falha ao iniciar os serviços." }

Write-Host "A aguardar o backend..."
for ($i = 0; $i -lt 60; $i++) {
    try { if ((Invoke-WebRequest -UseBasicParsing http://localhost:8000/api/v1/health).StatusCode -eq 200) { break } } catch {}
    Start-Sleep -Seconds 2
}
Write-Host ""
Write-Host "DX-CRM pronto:" -ForegroundColor Green
Write-Host "  Aplicação:     http://localhost:3000"
Write-Host "  API:           http://localhost:8000"
Write-Host "  Documentação:  http://localhost:8000/docs"
