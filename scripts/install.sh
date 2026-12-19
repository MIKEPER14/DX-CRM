#!/usr/bin/env bash
# DX-CRM — Instalador Linux / WSL2. Uso: ./scripts/install.sh [--demo]
set -euo pipefail
cd "$(dirname "$0")/.."

command -v docker >/dev/null || { echo "Docker não encontrado. Instale o Docker Engine com o plugin compose."; exit 1; }
docker info >/dev/null 2>&1 || { echo "O Docker não está a correr."; exit 1; }

secret() { head -c "${1:-32}" /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "${2:-43}"; }

if [ ! -f .env ]; then
  read -rp "Email do Super Administrador: " EMAIL
  ADMIN_PW="Dx$(secret 12 14)9a"
  DEMO_PW="Demo$(secret 9 10)1a"
  sed -e "s|POSTGRES_PASSWORD=altere-me|POSTGRES_PASSWORD=$(secret)|" \
      -e "s|APP_DB_PASSWORD=altere-me|APP_DB_PASSWORD=$(secret)|" \
      -e "s|^SECRET_KEY=.*|SECRET_KEY=$(secret 48 60)|" \
      -e "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$(secret 48 60)|" \
      -e "s|^SUPERADMIN_EMAIL=.*|SUPERADMIN_EMAIL=${EMAIL}|" \
      -e "s|^SUPERADMIN_PASSWORD=.*|SUPERADMIN_PASSWORD=${ADMIN_PW}|" \
      -e "s|^DEMO_PASSWORD=.*|DEMO_PASSWORD=${DEMO_PW}|" .env.example > .env
  [ "${1:-}" = "--demo" ] && sed -i 's/^SEED_DEMO=false/SEED_DEMO=true/' .env
  chmod 600 .env
  echo
  echo "Guarde estes dados num gestor de palavras-passe:"
  echo "  Super Administrador: ${EMAIL} / ${ADMIN_PW}"
  echo "  Utilizadores de demonstração: palavra-passe ${DEMO_PW}"
  echo
else
  echo ".env já existe: mantido sem alterações."
fi

docker compose up -d --build
for _ in $(seq 1 60); do curl -fs http://localhost:8000/api/v1/health >/dev/null && break; sleep 2; done
echo "DX-CRM pronto: http://localhost:3000  ·  API http://localhost:8000/docs"
