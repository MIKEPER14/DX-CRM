# DX-CRM · by Digital Xperience

CRM multiempresa da Digital Xperience: leads, funis Kanban editáveis, webhooks de captação, indicadores
comerciais e de marketing, e base para integrações com Google, Meta, WhatsApp e o agente virtual Rafael.

> Estado: **Fases 1 a 10 concluídas — versão 1.0.0** (CRM multiempresa, Kanban, relatórios, captação e Rafael,
> ligações diretas às plataformas de marketing, caixa de entrada omnicanal, planos por cliente, newsletters,
> Infinity Response, automações comerciais, IA local com Ollama e, na Fase 10, 2FA, gestão de sessões, RGPD,
> cópias automáticas e publicação opcional com HTTPS — ver [docs/seguranca.md](docs/seguranca.md) e
> [docs/publicacao.md](docs/publicacao.md)).
> Ver [PLAN.md](PLAN.md) e [TASKS.md](TASKS.md).

## Arranque rápido (Windows 11)

Requisitos: Git, Docker Desktop (com WSL2) e, opcionalmente, Ollama.

```powershell
cd C:\Projetos
git clone https://github.com/MIKEPER14/DX-CRM.git
cd DX-CRM
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Demo
```

O instalador cria o `.env` com segredos aleatórios, mostra a palavra-passe do Super Administrador e executa
`docker compose up -d --build`. Sem o instalador: copie `.env.example` para `.env`, preencha-o e execute
`docker compose up -d --build`.

| Serviço | Endereço |
|---|---|
| Aplicação | http://localhost:3000 |
| API | http://localhost:8000 |
| Documentação da API (Swagger) | http://localhost:8000/docs |

Os serviços só ficam acessíveis neste computador (`127.0.0.1`). PostgreSQL, Redis, Qdrant e Ollama não publicam portas.

### Dados de demonstração

Com `SEED_DEMO=true` (ou `-Demo` no instalador) são criadas 5 empresas fictícias, 10 utilizadores, 200 leads,
85 oportunidades (50 em aberto, 20 ganhas, 15 perdidas), 3 funis na primeira empresa e métricas de marketing simuladas.
Utilizadores: `admin1@demo.dx-crm.example` … `admin5@…`, `comercial1@…` … `comercial4@…`, `gestor@demo.dx-crm.example`,
com a palavra-passe `DEMO_PASSWORD` do `.env`. Tudo fica identificado como **DEMONSTRAÇÃO** e pode ser removido em
Configurações (ou `docker compose exec backend python -m app.cli remove-demo`) sem afetar dados reais.

## Estrutura

```
backend/         API FastAPI, SQLAlchemy, Alembic (migrações + RLS), testes
frontend/        React + TypeScript + Vite + Tailwind
docs/            Manuais de instalação, utilização, integrações e arquitetura
scripts/         Instaladores, atualização, cópias de segurança e reposição
.github/workflows CI: testes backend (PostgreSQL real), typecheck/testes/build frontend, build Docker
infrastructure/  Cópias automáticas (serviço backup), Caddy (HTTPS) — ver infrastructure/README.md
database/ integrations/ automations/ ai/ workers/ tests/   pastas de documentação (o código está em backend/ e frontend/)
```

## Desenvolvimento

```bash
# Backend
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
cp ../.env.example .env   # ajustar DATABASE_URL/DATABASE_ADMIN_URL para o PostgreSQL local
python -m app.cli bootstrap && uvicorn app.main:app --reload
pytest                     # requer PostgreSQL; ver backend/tests/conftest.py

# Frontend
cd frontend && npm install && npm run dev   # http://localhost:3000 (proxy /api -> :8000)
npm run typecheck && npm test
```

## Documentação

- [Manual de instalação](docs/instalacao.md)
- [Manual de utilização](docs/utilizacao.md)
- [Manual de integrações e webhooks](docs/integracoes.md)
- [Arquitetura e segurança](docs/arquitetura.md)
- [Ligações às plataformas de marketing](docs/ligacoes-plataformas.md)
- [Canais de comunicação](docs/canais-comunicacao.md)
- [Planos por cliente, newsletters e Infinity Response](docs/planos-newsletters-infinity.md)
