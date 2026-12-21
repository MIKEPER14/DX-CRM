# Arquitetura e segurança — DX-CRM

## Visão geral

```
Navegador ──► frontend (nginx :3000, só 127.0.0.1) ──/api──► backend FastAPI (:8000, só 127.0.0.1)
                                                              │
                                     ┌────────────────────────┼─────────────────────┐
                                     ▼                        ▼                     ▼
                              PostgreSQL 16 (RLS)        Redis 7            Qdrant (+ Ollama em Docker,
                              rede interna               rede interna       perfil "ai", ou no Windows)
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
| `services/platform_http.py` | cliente HTTP comum às APIs oficiais (erros legíveis; os testes substituem o transporte) |
| `services/oauth.py` | OAuth 2.0 Google/Meta/Microsoft: URL com `state` + PKCE, troca e renovação de tokens, revogação |
| `services/connectors.py` | descoberta de recursos e sincronização (GA4, Google Ads, Meta Ads, Search Console, Business Profile, seguidores) |
| `services/calendar_sync.py` | reuniões CRM → Google Calendar / Outlook (sem convidados) |
| `services/scheduler.py` | ciclo em segundo plano (sincronização, calendários, envio de conversões, leitura de email) com bloqueio no Redis |
| `services/channel_providers.py` | fornecedores dos canais (WhatsApp Cloud API, Messenger/Instagram, SMTP/IMAP): enviar, testar, modelos |
| `services/inbox.py` | conversas e mensagens: receção idempotente, criação de lead, regras de envio (24 h, `HUMAN_AGENT`, modelos, exclusões, modo de teste) |
| `routers/inbox.py`, `routers/channels.py`, `routers/public_messaging.py` | caixa de entrada, configuração dos canais, webhook da Meta e chat do website |
| `services/workflows.py`, `services/automation_events.py`, `services/automation_scans.py` | motor de workflows (validação, condições, ações, esperas, prevenção de ciclos), emissão de eventos e verificações periódicas |
| `services/notifications.py`, `services/report_schedules.py` | centro de notificações e relatórios agendados |
| `worker.py` | serviço `worker`: fila de eventos e tarefas periódicas (no Docker, o backend não as executa) |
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
- **TrackingSite** / **TrackingTouch** (visitas com atribuição e consentimento), **LeadForm** (formulários
  alojados), **AgentKey** (só o hash SHA-256 do token) / **AgentAction** (registo) / **AgentConversation**
  (pausa quando um comercial assume), **ConversionSettings** / **ConversionEvent** (único por empresa +
  plataforma + chave de deduplicação), **Proposal** (linhas JSONB, totais em `Decimal`), **Document** (metadados;
  o ficheiro fica em `UPLOADS_DIR/<empresa>/<uuid>`). Migração `0005`.
- **IntegrationConnection** (ligação OAuth por empresa; marketing ou calendário pessoal; tokens cifrados),
  **IntegrationAsset** (recurso descoberto, ativado pelo administrador), **SyncRun** (registo), **OAuthState**
  (`state` de uso único, 10 min, verificador PKCE), **AnalyticsDaily**, **SearchConsoleDaily**,
  **BusinessMetricDaily**, **BusinessReview**, **SocialDaily**; `MarketingMetric` ganha `account_id`,
  `campaign_id` e `asset_id` (único por empresa + dia + plataforma + conta + campanha); `Meeting.external_refs`;
  envio das conversões (`attempts`, `sent_at`, `response`). Migração `0006`, todas com RLS.
- **Channel** (canal por empresa; `kind` + `external_id` únicos em todo o CRM para encaminhar os webhooks;
  segredos cifrados; `mode` test/live), **Conversation** (fio por canal e remetente, ligado ao contacto e à
  oportunidade; responsável, `handled_by` humano/agente, por ler, exclusão), **Message** (`in`/`out`/`note`,
  estado de entrega, anexos guardados como Documentos), **QuickReply**, **MessageTemplate** (modelos do WhatsApp).
  `Opportunity.unread_messages` é a soma das conversas. Migração `0007`, todas com RLS.
- `Tenant.modules` (módulos contratados; NULL = sem restrições), **NewsletterConnection** (chave cifrada, `mode`
  test/live), **NewsletterList**, **NewsletterCampaign** (valores devolvidos pela plataforma), **NewsletterExclusion**,
  **NewsletterPush** (registo de cada envio), **ExternalCrmConnection** (Infinity Response: token cifrado, chave e
  segredo do webhook), **ExternalContactLink** (contacto ↔ ID externo, impressão digital da última troca).
  Migração `0008`, todas com RLS.
- **AiSettings** (IA ativa, fornecedor externo autorizado, regras de lead scoring), **AiConversation** /
  **AiMessage** (conversas privadas e consultas usadas), **AiSuggestion** (rascunhos para aprovação humana),
  **AiInsight**, **KnowledgeSource** / **KnowledgeChunk** (vetores no Qdrant), **KpiMonitor**;
  `Opportunity.score_details`. Migração `0010`, todas com RLS.

## Isolamento multiempresa

1. **Aplicação**: cada pedido resolve as empresas autorizadas para o perfil e filtra por elas.
2. **Base de dados**: Row Level Security em todas as tabelas com `tenant_id` (migração `0002`), política
   `tenant_isolation` com a função `dx_tenant_ok()`. A aplicação liga-se com a role `dx_app`, **sem
   BYPASSRLS**; mesmo um erro de código não devolve dados de outra empresa. Os testes confirmam leitura e escrita
   recusadas ao nível da base de dados. As tabelas `companies` e `custom_fields` (migração `0003`) e `tasks`, `meetings`, `report_templates`, `goals`
   (migração `0004`) e as 10 tabelas da Fase 4 (migração `0005`) têm a mesma política.
3. **Relatórios multicliente**: o servidor valida cada empresa pedida (Super Administrador: todas; Gestor de
   Conta: apenas as atribuídas; restantes: só a própria) e calcula cada uma numa transação com o RLS limitado a
   essa empresa.

## Segurança

- Sessão em cookie `httpOnly`, `SameSite=Strict` (`Secure` com `COOKIE_SECURE=true`). Cada login cria uma linha
  em `user_sessions` (o JWT leva o `sid`); `deps.get_ctx` valida-a em cada pedido (terminada, expirada ou inativa
  há mais de `SESSION_IDLE_MINUTES` → 401), por isso terminar uma sessão invalida-a mesmo que o cookie seja copiado.
- 2FA TOTP (`services/mfa.py`, segredo cifrado, códigos de recuperação em hash, contador anti-reutilização);
  login em dois passos com um token de finalidade `mfa` de 5 minutos que nunca vale como sessão. Perfis em
  `MFA_REQUIRED_ROLES` só acedem a `/auth/*` até ativarem a 2FA (403 `mfa_setup_required`).
- Bloqueio de conta após `LOGIN_LOCKOUT_ATTEMPTS` falhas; recuperação de palavra-passe com token de uso único
  (só o hash em `password_resets`) e email por `services/mailer.py`.
- RGPD (`services/privacy.py`): exportação JSON, anonimização do contacto e políticas de retenção por empresa
  (`privacy_settings`, aplicadas pelo worker); registo em `data_erasures`.
- Proteção CSRF: escritas exigem o cabeçalho `X-DX-CSRF: 1`.
- Limitação de tentativas de login e de pedidos a webhooks (Redis, com alternativa em memória).
- Cabeçalhos de segurança: Content-Security-Policy (nginx), X-Frame-Options, nosniff, Referrer-Policy,
  Permissions-Policy, HSTS com HTTPS e `Cache-Control: no-store` na API. O nginx só aceita `X-Forwarded-For` da
  rede interna do Docker (Caddy/cloudflared).
- Auditoria de alterações relevantes (quem, quando, o quê, IP).
- **Módulos contratados** (Fase 7): `deps.get_ctx` recusa (403 `module_not_contracted`) os pedidos às rotas de
  módulos fora do plano da empresa ativa; os endpoints públicos, a API dos agentes e as tarefas automáticas fazem a
  mesma verificação. O frontend apenas esconde o que o servidor já bloqueia.
- Contentores sem root; PostgreSQL, Redis, Qdrant e Ollama sem portas publicadas.
- A IA (Fase 9) nunca executa SQL gerado pelo modelo: só 12 consultas predefinidas, validadas e com o RLS e as
  permissões do utilizador; a pesquisa semântica filtra por empresa no Qdrant e relê os excertos com RLS; nada
  gerado é enviado ou publicado sem aprovação humana (ver [ia.md](ia.md)).
- **Endpoints públicos** (`/api/v1/public/…`: tracking e formulários): identificam a chave pública com o RLS em
  modo de sistema e, logo a seguir, limitam o RLS à empresa dona; limite de pedidos por IP e por chave; tamanho
  máximo do pedido; domínios autorizados (Origin/Referer e `frame-ancestors`); CSP com nonce nas páginas dos
  formulários; nada é guardado sem consentimento.
- **API dos agentes** (`/api/v1/agent/…`): token Bearer por empresa, permissões por ação, cada ação numa
  transação própria e sempre registada; o agente só move para fases abertas e é bloqueado quando a conversa foi
  assumida. Isento de CSRF por não usar cookies.
- **Documentos**: extensão permitida confirmada pelos primeiros bytes, limite de tamanho, nome de ficheiro
  saneado, caminho sem travessia de diretórios, download como anexo com `nosniff` e CSP `sandbox`.

## Frontend (`frontend/src`)

React 19 + TypeScript + Vite, Tailwind 4, TanStack Query, React Router, dnd-kit (Kanban e dashboard),
Recharts, Radix (diálogos e menus). Rotas carregadas a pedido. `lib/api.ts` envia o cabeçalho CSRF e a empresa
ativa (`X-DX-Tenant`).

## Testes e CI

- `backend/tests`: autenticação, sessões, 2FA, recuperação de palavra-passe, RGPD, CSRF, isolamento (API e RLS),
  perfis, Kanban, webhooks, métricas, dashboard, demo e um ficheiro por fase.
- `frontend`: typecheck, testes unitários (vitest) e build.
- `.github/workflows/ci.yml` corre tudo em cada push/PR, incluindo `docker compose build`.
