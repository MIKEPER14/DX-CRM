# infrastructure/

Configuração de infraestrutura usada pelo `docker-compose.yml`. Nada aqui é ativado por omissão.

| Pasta | Serviço | Como ativar | Guia |
|---|---|---|---|
| `backup/` | `backup`: cópias diárias da base de dados e dos documentos para `./backups` | sempre ativo (`docker compose up -d`) | [docs/backups.md](../docs/backups.md) |
| `caddy/` | `caddy`: HTTPS automático (Let's Encrypt) num domínio próprio | `docker compose --profile proxy up -d` | [docs/publicacao.md](../docs/publicacao.md) |
| — | `cloudflared`: Cloudflare Tunnel, sem abrir portas no router | `docker compose --profile tunnel up -d` | [docs/publicacao.md](../docs/publicacao.md) |

Os serviços de dados (PostgreSQL, Redis, Qdrant e Ollama) nunca publicam portas. O frontend e o backend ficam
ligados apenas a `127.0.0.1`; a publicação na Internet só acontece através do Caddy ou do Cloudflare Tunnel.
