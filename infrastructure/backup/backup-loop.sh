#!/bin/sh
# Cópias de segurança automáticas (serviço «backup» do docker-compose).
# Todos os dias à hora BACKUP_HOUR (fuso Europe/Lisbon): pg_dump da base de dados + arquivo dos documentos
# carregados, apaga cópias com mais de BACKUP_RETENTION_DAYS dias e escreve o estado em last_backup.json
# (lido pela página «Monitorização do sistema»). Sem portas expostas; só fala com o PostgreSQL da rede interna.
set -u
DIR="${BACKUP_DIR:-/backups}"
HOUR="${BACKUP_HOUR:-2}"
KEEP="${BACKUP_RETENTION_DAYS:-14}"
mkdir -p "$DIR"

status() { # $1=ok|error  $2=db file  $3=uploads file  $4=mensagem de erro
  printf '{"status":"%s","finished_at":"%s","database_file":"%s","uploads_file":"%s","error":"%s"}\n' \
    "$1" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$2" "$3" "$4" > "$DIR/last_backup.json.tmp" \
    && mv "$DIR/last_backup.json.tmp" "$DIR/last_backup.json"
}

run_backup() {
  ts="$(date +%Y%m%d-%H%M%S)"
  db="dxcrm-$ts.dump"
  up="uploads-$ts.tar.gz"
  if ! PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h "${BACKUP_PGHOST:-postgres}" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f "$DIR/$db.part"; then
    rm -f "$DIR/$db.part"; status error "" "" "pg_dump falhou"; echo "ERRO: pg_dump falhou"; return 1
  fi
  mv "$DIR/$db.part" "$DIR/$db"
  if [ -d "${UPLOADS_ROOT:-/data}/uploads" ]; then
    tar -C "${UPLOADS_ROOT:-/data}" -czf "$DIR/$up.part" uploads && mv "$DIR/$up.part" "$DIR/$up" || { rm -f "$DIR/$up.part"; up=""; }
  else
    up=""
  fi
  find "$DIR" -maxdepth 1 \( -name 'dxcrm-*.dump' -o -name 'uploads-*.tar.gz' \) -mtime +"$KEEP" -delete
  status ok "$db" "$up" ""
  echo "Cópia criada: $db ${up:+e $up}"
}

if [ "${1:-}" = "now" ]; then
  run_backup
  exit $?
fi

echo "Serviço de cópias iniciado: todos os dias às ${HOUR}h, mantém ${KEEP} dias."
last=""
while true; do
  today="$(date +%Y-%m-%d)"
  if [ "$(date +%H | sed 's/^0//')" = "$HOUR" ] && [ "$last" != "$today" ]; then
    run_backup && last="$today"
  fi
  sleep 300
done
