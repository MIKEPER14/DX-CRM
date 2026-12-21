#!/usr/bin/env bash
# Repõe uma cópia de segurança. ATENÇÃO: substitui os dados atuais.
# Uso: ./scripts/restore.sh backups/dxcrm-AAAAMMDD-HHMMSS.dump [backups/uploads-AAAAMMDD-HHMMSS.tar.gz]
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f "${1:-}" ] || { echo "Indique o ficheiro .dump a repor (pasta backups/)."; exit 1; }
[ -z "${2:-}" ] || [ -f "$2" ] || { echo "Ficheiro de documentos não encontrado: $2"; exit 1; }
set -a; . ./.env; set +a
read -rp "Isto substitui TODOS os dados atuais por '$1'. Escreva REPOR para continuar: " OK
[ "$OK" = "REPOR" ] || { echo "Cancelado."; exit 1; }
docker compose stop backend worker
docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-dxadmin}" -d "${POSTGRES_DB:-dxcrm}" --clean --if-exists < "$1"
if [ -n "${2:-}" ]; then
  # Documentos: o contentor temporário monta o volume de uploads e extrai o arquivo.
  docker compose run --rm --no-deps -T --entrypoint sh -v "$(pwd)/$2:/tmp/uploads.tar.gz:ro" backend \
    -c 'rm -rf /data/uploads/* && tar -C /data -xzf /tmp/uploads.tar.gz'
fi
docker compose start backend worker
echo "Reposição concluída."
