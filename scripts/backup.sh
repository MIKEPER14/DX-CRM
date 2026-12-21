#!/usr/bin/env bash
# Cópia de segurança manual (imediata) para ./backups (mantém as últimas 14). As cópias diárias automáticas
# são feitas pelo serviço «backup» do docker-compose (ver docs/backups.md).
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
mkdir -p backups
FILE="backups/dxcrm-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-dxadmin}" -d "${POSTGRES_DB:-dxcrm}" -Fc > "$FILE"
ls -1t backups/dxcrm-*.dump | tail -n +15 | xargs -r rm --
# Documentos carregados (volume uploads)
DOCS="backups/uploads-$(date +%Y%m%d-%H%M%S).tar.gz"
docker compose exec -T backend tar -C /data -czf - uploads > "$DOCS"
ls -1t backups/uploads-*.tar.gz | tail -n +15 | xargs -r rm --
echo "Cópia criada: $FILE e $DOCS"
