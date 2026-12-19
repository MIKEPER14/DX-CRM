#!/usr/bin/env bash
# Repõe uma cópia de segurança. ATENÇÃO: substitui os dados atuais. Uso: ./scripts/restore.sh backups/ficheiro.dump
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f "${1:-}" ] || { echo "Indique o ficheiro .dump a repor."; exit 1; }
set -a; . ./.env; set +a
read -rp "Isto substitui TODOS os dados atuais por '$1'. Escreva REPOR para continuar: " OK
[ "$OK" = "REPOR" ] || { echo "Cancelado."; exit 1; }
docker compose stop backend
docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-dxadmin}" -d "${POSTGRES_DB:-dxcrm}" --clean --if-exists < "$1"
docker compose start backend
echo "Reposição concluída."
