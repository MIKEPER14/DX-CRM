# Cópia de segurança manual (imediata) para .\backups (mantém as últimas 14). As cópias diárias automáticas
# são feitas pelo serviço «backup» do docker-compose (ver docs/backups.md).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$vars = @{}
Get-Content .env | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object { $k, $v = $_ -split '=', 2; $vars[$k.Trim()] = $v.Trim() }
$user = if ($vars["POSTGRES_USER"]) { $vars["POSTGRES_USER"] } else { "dxadmin" }
$db = if ($vars["POSTGRES_DB"]) { $vars["POSTGRES_DB"] } else { "dxcrm" }
New-Item -ItemType Directory -Force -Path backups | Out-Null
$file = "backups\dxcrm-$(Get-Date -Format yyyyMMdd-HHmmss).dump"
# Copiar dentro do contentor e depois para o anfitrião evita corromper o ficheiro binário no PowerShell.
docker compose exec -T postgres pg_dump -U $user -d $db -Fc -f /tmp/backup.dump
docker compose cp postgres:/tmp/backup.dump $file
docker compose exec -T postgres rm /tmp/backup.dump
Get-ChildItem backups\dxcrm-*.dump | Sort-Object LastWriteTime -Descending | Select-Object -Skip 14 | Remove-Item
# Documentos carregados (volume uploads)
$docs = "backups\uploads-$(Get-Date -Format yyyyMMdd-HHmmss).tar.gz"
docker compose exec -T backend tar -C /data -czf /tmp/uploads.tar.gz uploads
docker compose cp backend:/tmp/uploads.tar.gz $docs
docker compose exec -T backend rm /tmp/uploads.tar.gz
Get-ChildItem backups\uploads-*.tar.gz | Sort-Object LastWriteTime -Descending | Select-Object -Skip 14 | Remove-Item
Write-Host "Cópia criada: $file e $docs" -ForegroundColor Green
