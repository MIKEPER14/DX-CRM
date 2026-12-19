#!/usr/bin/env bash
# Atualiza o DX-CRM: cópia de segurança, git pull, reconstrução (as migrações correm no arranque).
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/backup.sh
git pull --ff-only
docker compose up -d --build
echo "Atualização concluída."
