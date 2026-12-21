# CLAUDE.md — instruções para agentes no repositório DX-CRM

## Contexto
CRM multiempresa da Digital Xperience (agência de marketing digital). Requisitos completos no "PROMPT MASTER"
resumido em PLAN.md. Interface e documentação em **Português de Portugal**; moeda EUR; fuso Europe/Lisbon; datas DD/MM/AAAA.

## Regras obrigatórias
- Nunca colocar passwords, tokens ou credenciais no código ou no Git. Só em `.env` (ignorado) — manter `.env.example` sem valores reais.
- Não enviar mensagens reais, não alterar campanhas reais, não publicar serviços na Internet, não usar dados reais de clientes em testes.
- Não eliminar dados existentes sem autorização.
- Não criar botões que aparentem funcionar sem funcionalidade: módulos futuros usam a página "Módulo ainda não disponível".
- Nunca apresentar métricas simuladas como reais. Dados demo têm `is_demo = true` e pertencem a empresas demo.
- O agente Rafael é um projeto independente: integrar apenas por API/webhooks, sem acesso direto à base de dados.
- Integrações dependentes de credenciais externas: criar conector + configuração, deixar "pendente" e avançar.
- Nunca declarar uma funcionalidade concluída sem a testar. Atualizar TASKS.md e CHANGELOG.md no fim de cada fase.

## Arquitetura (resumo)
- `backend/app`: FastAPI. `deps.get_ctx` resolve utilizador, perfil e empresas autorizadas; `db.set_rls` aplica
  `app.tenant_ids`/`app.bypass_rls` em cada transação. A app liga-se com uma role **sem BYPASSRLS**; migrações usam a role admin.
- RLS: função `dx_tenant_ok(tenant_id)` + política `tenant_isolation` em todas as tabelas com `tenant_id` (migração 0002).
  Novas tabelas multiempresa: adicionar `tenant_id`, política RLS numa nova migração e incluir em `RLS_TABLES`.
- Conceitos separados: Contact (pessoa) · Lead (cada entrada + atribuição) · Opportunity (negócio no Kanban) · Activity (histórico).
- Concorrência: `Opportunity.version` (bloqueio otimista, 409 em conflito).
- Escritas exigem cabeçalho `X-DX-CSRF: 1`; sessão em cookie httpOnly `dx_session` (JWT).
- Endpoints públicos (`/api/v1/public/…`, tracking e formulários) identificam a chave com bypass e limitam logo o RLS
  à empresa dona; a API dos agentes (`/api/v1/agent/…`, token Bearer `dxa_…`) regista todas as ações em `agent_actions`
  e nunca dá acesso direto à base de dados. Ambos estão isentos de CSRF (sem cookies).
- Conversões: só são enviadas em modo de produção (ativado pelo administrador, com validação); eventos de teste e
  demo nunca. Ligações às plataformas: OAuth por empresa (`services/oauth.py`, tokens cifrados), conectores só de
  leitura em `services/connectors.py`; todo o HTTP passa por `services/platform_http.py`, e os testes usam
  `set_transport(httpx.MockTransport)` — nenhum teste fala com as plataformas reais. Sem Windsor.ai.
- Calendários: CRM → Google/Outlook sem convidados (`sendUpdates=none`), para nunca enviar convites.
- Caixa de entrada: canais em `services/channel_providers.py`, regras em `services/inbox.py` (`send_message` é o
  único caminho de envio, para pessoas e agentes). Canais começam em modo de teste; demo nunca envia. Webhook da
  Meta valida `X-Hub-Signature-256`; email por IMAP só leitura. Nos testes, `_smtp`/`_imap` são substituídos.
- Planos e módulos (`services/modules.py`): `deps.get_ctx` bloqueia rotas de módulos não contratados pelo caminho
  (`PATH_RULES`); endpoints públicos, API dos agentes e tarefas automáticas usam `tenant_has`. Rotas de um módulo novo:
  acrescentar a regra em `PATH_RULES` e `module` no item de `nav.ts`/`ModuleGate` no frontend. `Tenant.modules = None`
  significa sem restrições.
- Newsletters (`services/newsletter_providers.py`, `services/newsletters.py`): só leitura de estatísticas/listas e envio
  de contactos com consentimento (fora de `newsletter_exclusions`) em modo de produção; nunca enviar campanhas.
- Infinity Response (`services/infinity.py`): só a API oficial HighLevel (`contacts/search`, `contacts/upsert`), CSV/Excel
  e webhook `/api/v1/public/infinity/<chave>`. `external_contact_links.last_hash` evita duplicados e ciclos.
- Automações (`services/workflows.py`): eventos emitidos a partir de `audit.activity()` (`services/automation_events.py`,
  só quando há workflow ativo), fila `workflow_events` processada pelo serviço `worker` (`python -m app.worker`;
  no Docker o backend tem `SCHEDULER_ENABLED=false`). Cadeia em contextvar evita ciclos; `suppressed()` para seeds e
  testes manuais. Ações externas só em modo de produção e nunca em demo. Pesquisas periódicas em
  `services/automation_scans.py`; relatórios agendados em `services/report_schedules.py`; notificações em
  `services/notifications.py`. Módulo `automacoes`.
- IA local (Fase 9, módulo `ia`): todo o acesso ao modelo passa por `services/llm.py` (Ollama ou API compatível com
  OpenAI; `ensure_allowed` respeita `ai_settings` da empresa e a autorização para fornecedor externo; HTTP pelo
  transporte de `platform_http`, por isso os testes simulam o Ollama/Qdrant com `MockTransport`). O modelo **nunca**
  executa SQL: só pode chamar as consultas de `services/ai_tools.py` (argumentos Pydantic com `extra="forbid"`,
  RLS e permissões do utilizador). Nova consulta = nova entrada em `TOOLS`, nunca SQL dinâmico. RAG em
  `services/knowledge.py` + `services/vectorstore.py` (filtro por `tenant_id` no Qdrant e releitura dos excertos com
  RLS). Sugestões (`services/ai_generate.py`) ficam em rascunho até uma pessoa aplicar; publicar respostas a
  avaliações só por administradores e nunca em demo. Lead scoring em `services/lead_scoring.py`, insights em
  `services/insights.py`, KPI em `services/kpi.py` (tarefas periódicas no `worker`).
- Segurança (Fase 10): sessões em `user_sessions` (JWT com `sid`, validadas em `deps.get_ctx`); 2FA em
  `services/mfa.py`; tokens com `purpose` nunca valem como sessão; recuperação de palavra-passe só guarda o hash.
  `user_sessions` e `password_resets` não têm RLS: só se leem para o próprio utilizador ou para utilizadores já
  visíveis pelo RLS de `users`; as regras de quem gere quem estão em `routers/admin.py` e `routers/security_admin.py`. Nos testes, `mailer._smtp` é substituído.
- RGPD (`services/privacy.py`): eliminação = anonimização (nunca apagar oportunidades/valores); retenção desligada
  por omissão. Nova tabela com dados pessoais → incluir na exportação e na eliminação.
- Infraestrutura: serviço `backup` (sempre), `caddy` (perfil `proxy`) e `cloudflared` (perfil `tunnel`);
  nunca ativar perfis de publicação sem pedido explícito.
- Ficheiros carregados: `services/storage.py` (validação por conteúdo, `UPLOADS_DIR/<empresa>/<uuid>`).
- `frontend/src`: React Router, TanStack Query, dnd-kit, Recharts, componentes em `components/ui`.

## Comandos
- Testes backend: `cd backend && pytest` (PostgreSQL local; `TEST_DATABASE_ADMIN_URL` opcional).
- Frontend: `cd frontend && npm run typecheck && npm test && npm run build`.
- Arranque completo: `docker compose up -d --build`.
- Nova migração: `cd backend && alembic revision --autogenerate -m "descricao"` (rever o ficheiro gerado).
