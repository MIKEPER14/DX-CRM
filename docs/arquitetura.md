# Arquitetura e segurança — DX-CRM

## Visão geral

```
Navegador ──► frontend (nginx :3000, só 127.0.0.1) ──/api──► backend FastAPI (:8000, só 127.0.0.1)
                                                              │
                                     ┌────────────────────────┼─────────────────────┐
                                     ▼                        ▼                     ▼
                              PostgreSQL 16 (RLS)        Redis 7            Qdrant + Ollama
                              rede interna               rede interna       perfil "ai" (Fase 9)
Formulários / Rafael / n8n ──► POST /api/v1/hooks/{id}  (token por webhook)
```

## Backend (`backend/app`)

| Módulo | Função |
|---|---|
| `config.py` | configuração por variáveis de ambiente (nenhum segredo no código) |
| `db.py` | sessões SQLAlchemy; aplica `app.tenant_ids` / `app.bypass_rls` no início de cada transação |
| `deps.py` | `get_ctx`: utilizador, perfil e empresas autorizadas; `writer`, `admin`, `require_roles` |
| `security.py` | bcrypt, JWT, cifra Fernet dos segredos de webhook, validação de palavras-passe |
| `routers/` | auth, pipelines, opportunities, leads, webhooks, dashboard, admin, system |
| `services/ingest.py` | normalização e receção de leads |
| `services/metrics.py` | fórmulas (CPL, CPA, ROAS, conversão, CAC, CTR, CPC, CPM) com divisão segura |
| `services/demo.py` | criação e remoção dos dados de demonstração |
| `cli.py` | `bootstrap` (role da app, migrações, permissões, Super Admin), `seed-demo`, `remove-demo` |

## Modelo de dados

- **Tenant** (empresa) → **User**, **Pipeline** → **Stage** (com `kind` aberto/ganho/perdido, probabilidade,
  prazo máximo, campos obrigatórios, motivos de perda).
- **Contact** (pessoa, única por email/telefone) → **Lead** (cada entrada, com atribuição) →
  **Opportunity** (negócio no Kanban, `version` para bloqueio otimista) → **Activity** (histórico).
- **Webhook** / **WebhookEvent** (registo de cada pedido e chave de idempotência), **MarketingMetric** (investimento e métricas por plataforma),
  **Dashboard** (layouts guardados), **UserTenantAccess** (empresas do Gestor de Conta), **AuditLog**.
- **Company** (conta B2B) ← `Contact.company_id` (o `company_name` do contacto é mantido sincronizado).
- **CustomField** (definição por empresa e entidade; valores em `custom` JSONB). Fórmulas analisadas com `ast`
  numa lista restrita de operações (sem `eval`), avaliadas no servidor.
- `Pipeline.allowed_user_ids` (vazio = toda a equipa; administradores veem sempre tudo) e
  `Stage.default_owner_id` (responsável atribuído quando a oportunidade entra na coluna sem responsável).
- **Task** (com recorrência; ao concluir cria a próxima mantendo a hora de Lisboa), **Meeting** (estado e resultado,
  exportação .ics), **ReportTemplate** (configuração JSONB e logótipo validado), **Goal** (meta por período,
  empresa ou comercial). Migração `0004`.

## Isolamento multiempresa

1. **Aplicação**: cada pedido resolve as empresas autorizadas para o perfil e filtra por elas.
2. **Base de dados**: Row Level Security em todas as tabelas com `tenant_id` (migração `0002`), política
   `tenant_isolation` com a função `dx_tenant_ok()`. A aplicação liga-se com a role `dx_app`, **sem
   BYPASSRLS**; mesmo um erro de código não devolve dados de outra empresa. Os testes confirmam leitura e escrita
   recusadas ao nível da base de dados. As tabelas `companies` e `custom_fields` (migração `0003`) e `tasks`, `meetings`, `report_templates`, `goals`
   (migração `0004`) têm a mesma política.
3. **Relatórios multicliente**: o servidor valida cada empresa pedida (Super Administrador: todas; Gestor de
   Conta: apenas as atribuídas; restantes: só a própria) e calcula cada uma numa transação com o RLS limitado a
   essa empresa.

## Segurança

- Sessão em cookie `httpOnly`, `SameSite=Strict` (`Secure` com `COOKIE_SECURE=true`); "terminar todas as sessões"
  invalida tokens antigos.
- Proteção CSRF: escritas exigem o cabeçalho `X-DX-CSRF: 1`.
- Limitação de tentativas de login e de pedidos a webhooks (Redis, com alternativa em memória).
- Cabeçalhos de segurança (X-Frame-Options, nosniff, Referrer-Policy).
- Auditoria de alterações relevantes (quem, quando, o quê, IP).
- Contentores sem root; PostgreSQL, Redis, Qdrant e Ollama sem portas publicadas.
- A IA (Fase 9) nunca executará SQL gerado pelo modelo; só ferramentas predefinidas e com permissões.

## Frontend (`frontend/src`)

React 19 + TypeScript + Vite, Tailwind 4, TanStack Query, React Router, dnd-kit (Kanban e dashboard),
Recharts, Radix (diálogos e menus). Rotas carregadas a pedido. `lib/api.ts` envia o cabeçalho CSRF e a empresa
ativa (`X-DX-Tenant`).

## Testes e CI

- `backend/tests`: autenticação, CSRF, isolamento (API e RLS), perfis, Kanban, webhooks, métricas, dashboard, demo.
- `frontend`: typecheck, testes unitários (vitest) e build.
- `.github/workflows/ci.yml` corre tudo em cada push/PR, incluindo `docker compose build`.
