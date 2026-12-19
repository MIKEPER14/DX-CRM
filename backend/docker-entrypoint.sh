#!/bin/sh
set -e
# Cria a role da aplicação, aplica migrações e cria o Super Administrador (idempotente).
python -m app.cli bootstrap
if [ "${SEED_DEMO:-false}" = "true" ]; then
  python -m app.cli seed-demo
fi
exec "$@"
