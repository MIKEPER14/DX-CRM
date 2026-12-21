# PLAN.md — Plano do DX-CRM

## Objetivo
Plataforma proprietária da Digital Xperience para disponibilizar um CRM integrado a todos os clientes, centralizando
leads, comunicações, vendas, resultados de marketing digital e agentes de IA, com isolamento total por empresa.

## Decisões técnicas
| Tema | Decisão | Motivo |
|---|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2.1, Alembic, Pydantic 2 | Stack pedida; tipagem forte; Swagger automático |
| Base de dados | PostgreSQL 16 com Row Level Security | Isolamento multiempresa garantido na própria base de dados |
| Contexto RLS | `set_config(..., true)` no início de cada transação (evento `after_begin`) | Nunca transita entre pedidos no pool |
| Roles BD | `dxadmin` (migrações) e `dx_app` (aplicação, NOBYPASSRLS) | A aplicação não consegue contornar o RLS |
| Sessão | JWT em cookie httpOnly SameSite=Strict + cabeçalho CSRF | Sem tokens acessíveis a JavaScript |
| Passwords | bcrypt (12 rondas), política mínima de 10 caracteres | |
| Credenciais de integrações | Encriptadas com Fernet (`ENCRYPTION_KEY`) | Ex.: tokens dos webhooks |
| Rate limiting | Redis (janela fixa) com alternativa em memória | Login e webhooks |
| Kanban | dnd-kit, atualização otimista, reversão em erro, `version` para conflitos | Requisito prioritário |
| Frontend | React 19, Vite 8, Tailwind 4, TanStack Query 5, Recharts 3, Radix UI | Stack pedida (componentes ao estilo shadcn) |
| Fórmulas | `backend/app/services/metrics.py`, divisão por zero devolve "—" | CPL, CPA, ROAS, conversão, ponderado, CAC |
| Atribuição | Origem inferida de UTMs/gclid/fbclid; lead separada de canal e agente | Evita contar o mesmo negócio várias vezes |
| IA | Ollama (Windows ou Docker com GPU) + Qdrant; API compatível com OpenAI opcional | Sem dependência de serviços pagos |

## Modelo de dados (v1)
`tenants`, `users`, `user_tenant_access`, `contacts`, `leads`, `opportunities`, `pipelines`, `stages`, `activities`,
`webhooks`, `webhook_events`, `marketing_metrics`, `dashboards`, `audit_log`.

Fase 2: `companies` (contas B2B, `contacts.company_id`), `custom_fields` (definições; valores em `custom` JSONB nos
contactos, empresas e oportunidades), `pipelines.allowed_user_ids`, `stages.default_owner_id`.

Fase 3: `tasks` (com recorrência), `meetings`, `report_templates` (configuração JSONB + logótipo), `goals`. Todas com
`tenant_id` e política RLS (migração `0004`).

Fase 4: `tracking_sites`, `tracking_touches`, `lead_forms`, `agent_keys`, `agent_actions`, `agent_conversations`,
`conversion_settings`, `conversion_events`, `proposals`, `documents`. Todas com `tenant_id` e política RLS
(migração `0005`). Ficheiros guardados fora da base de dados, no volume `uploads`.

Fase 7: `tenants.modules` (módulos contratados; NULL = sem restrições), `newsletter_connections`, `newsletter_lists`,
`newsletter_campaigns`, `newsletter_exclusions`, `newsletter_pushes`, `external_crm_connections`,
`external_contact_links`. Todas com `tenant_id` e política RLS (migração `0008`).

Fase 8: `workflows` (gatilho, desenho JSONB, modo teste/produção), `workflow_events` (fila persistente),
`workflow_runs` (execuções passo a passo, esperas), `notifications`, `report_schedules`, `report_deliveries`. Todas
com `tenant_id` e política RLS (migração `0009`).

Fase 9: `ai_settings` (por empresa: IA ativa, fornecedor externo autorizado, regras de lead scoring),
`ai_conversations` / `ai_messages` (conversas privadas e consultas usadas), `ai_suggestions` (rascunhos para aprovação),
`ai_insights`, `knowledge_sources` / `knowledge_chunks` (vetores no Qdrant), `kpi_monitors`; `opportunities.score_details`.
Todas com `tenant_id` e política RLS (migração `0010`).

## Fases
1. **Arquitetura, Docker, base de dados, autenticação, multiempresa, identidade visual e navegação** — concluída.
2. **Leads, contactos, empresas, campos personalizados e Kanban totalmente editável** — concluída (tipo de campo "Ficheiros" passa para a Fase 3 com Documentos; automações por coluna na Fase 8).
3. **Dashboard comercial, indicadores, gráficos, filtros e relatórios** — concluída (tarefas, reuniões, calendário, relatórios PDF/Excel/CSV, objetivos, comparação, rentabilidade). Propostas, Documentos e campo "Ficheiros" passam para a Fase 4; envio agendado de relatórios para a Fase 8.
4. **Webhooks, formulários, tracking, UTMs e integração com Rafael** — concluída (tracking com consentimento, formulários alojados, API do Rafael com permissões e pausa, conversões offline em modo de teste, Propostas, Documentos e campo "Ficheiros"). Sincronização de calendários passa para a Fase 5.
5. **Google Analytics, Google Ads, Meta Ads, Search Console, Google Business Profile** — concluída com ligações OAuth diretas às APIs oficiais por empresa (sem Windsor.ai), envio real das conversões atrás do modo de produção e sincronização Google Calendar/Outlook. Fica pendente de credenciais (ver docs/ligacoes-plataformas.md). Alertas de marketing passam para a Fase 8.
6. **WhatsApp, Messenger, Instagram, Email e caixa de entrada omnicanal** — concluída: caixa em três painéis, canais por empresa em modo de teste por omissão, webhook da Meta com assinatura, email por IMAP/SMTP, chat do website, regras das plataformas (24 h, modelos, `HUMAN_AGENT`, exclusões) e transferência para o agente virtual. A receção real da Meta e o chat no site público dependem da publicação (Fase 10).
7. **Infinity Response, newsletters e restantes integrações** — concluída, com planos comerciais e módulos por cliente (pedido do Miguel). A Infinity Response usa a API oficial HighLevel (plataforma em que assenta), com alternativa CSV/Excel e webhook. Sincronização automática das newsletters passa para a Fase 8.
8. **Automações e workflows visuais (React Flow), workers e filas persistentes** — concluída: editor visual, 12 gatilhos, condições e 13 ações, modo de teste, histórico, prevenção de ciclos, automações por coluna, follow-ups, alertas de marketing, centro de notificações, relatórios agendados e sincronização automática das newsletters (ver docs/automacoes.md).
9. **IA local (Ollama, RAG com Qdrant, ferramentas de consulta validadas) e Business Intelligence** — concluída: assistente de dados com 12 consultas validadas (sem SQL livre), Base de Conhecimento com RAG, resumos e sugestões com aprovação humana, respostas a avaliações, recomendações SEO, lead scoring, insights, monitorização de KPI e agentes virtuais (ver docs/ia.md). Módulo `ia` no plano Premium.
10. **Segurança, RGPD, otimização, testes e preparação para produção** — concluída (versão 1.0.0): 2FA TOTP com códigos de recuperação e obrigatoriedade por perfil, sessões individuais (listar/terminar, inatividade), bloqueio de conta, recuperação de palavra-passe por email ou ligação do administrador, página Segurança, matriz de Permissões, exportação/eliminação de dados pessoais e políticas de retenção (RGPD), monitorização do sistema, cópias automáticas diárias e reposição, CSP e cabeçalhos, reverse proxy Caddy com HTTPS e Cloudflare Tunnel opcionais (só configuração; nada publicado). Ver docs/seguranca.md, docs/backups.md e docs/publicacao.md.
