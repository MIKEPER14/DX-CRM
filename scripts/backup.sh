#!/usr/bin/env bash
# Cópia de segurança da base de dados para ./backups (mantém os últimos 14 ficheiros).
# Agendamento sugerido (cron diário às 02:00): 0 2 * * * /caminho/DX-CRM/scripts/backup.sh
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
