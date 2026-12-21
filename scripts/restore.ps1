# Repõe uma cópia de segurança. ATENÇÃO: substitui os dados atuais.
# Uso: .\scripts\restore.ps1 backups\dxcrm-AAAAMMDD-HHMMSS.dump [backups\uploads-AAAAMMDD-HHMMSS.tar.gz]
param(
  [Parameter(Mandatory = $true)][string]$Dump,
  [string]$Uploads
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path $Dump)) { Write-Host "Ficheiro não encontrado: $Dump" -ForegroundColor Red; exit 1 }
if ($Uploads -and -not (Test-Path $Uploads)) { Write-Host "Ficheiro não encontrado: $Uploads" -ForegroundColor Red; exit 1 }
$vars = @{}
Get-Content .env | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object { $k, $v = $_ -split '=', 2; $vars[$k.Trim()] = $v.Trim() }
$user = if ($vars["POSTGRES_USER"]) { $vars["POSTGRES_USER"] } else { "dxadmin" }
$db = if ($vars["POSTGRES_DB"]) { $vars["POSTGRES_DB"] } else { "dxcrm" }
$ok = Read-Host "Isto substitui TODOS os dados atuais por '$Dump'. Escreva REPOR para continuar"
if ($ok -ne "REPOR") { Write-Host "Cancelado."; exit 1 }
docker compose stop backend worker
# Copiar o ficheiro para dentro do contentor evita corromper o binário no PowerShell.
docker compose cp $Dump postgres:/tmp/restore.dump
docker compose exec -T postgres pg_restore -U $user -d $db --clean --if-exists /tmp/restore.dump
docker compose exec -T postgres rm /tmp/restore.dump
if ($Uploads) {
  $full = (Resolve-Path $Uploads).Path
  docker compose run --rm --no-deps -T --entrypoint sh -v "${full}:/tmp/uploads.tar.gz:ro" backend -c "rm -rf /data/uploads/* && tar -C /data -xzf /tmp/uploads.tar.gz"
}
docker compose start backend worker
Write-Host "Reposição concluída." -ForegroundColor Green
