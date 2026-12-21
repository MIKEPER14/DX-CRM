# Changelog

## [1.0.0] — 21/12/2026
### Adicionado (Fase 10)
- **Autenticação de dois fatores (TOTP)** com código QR, códigos de recuperação de uso único e início de sessão em
  dois passos; obrigatória por perfil com `MFA_REQUIRED_ROLES`.
- **Gestão de sessões**: cada login é uma sessão registada (navegador, IP, última atividade); listar e terminar
  sessões em Configurações e em Segurança; fim por inatividade (`SESSION_IDLE_MINUTES`).
- **Bloqueio de conta** após tentativas falhadas e **recuperação de palavra-passe** (email via SMTP ou ligação
  gerada pelo administrador).
- Páginas **Segurança**, **Permissões**, **Privacidade e RGPD** e **Monitorização do sistema**; «Auditoria e
  Segurança» passa a «Auditoria».
- **RGPD**: exportação e eliminação (anonimização) dos dados pessoais de um contacto; políticas de retenção por
  empresa com simulação; registo de eliminações; retenção da auditoria.
- **Cópias de segurança automáticas** (serviço `backup`) e `scripts/restore.ps1`; reposição de documentos.
- **Publicação opcional com HTTPS**: Caddy (`--profile proxy`) ou Cloudflare Tunnel (`--profile tunnel`).
- Guias `docs/seguranca.md`, `docs/backups.md` e `docs/publicacao.md`.

### Alterado
- Content-Security-Policy, Permissions-Policy, HSTS (com HTTPS), `Cache-Control: no-store` na API, gzip e IP real
  apenas a partir dos proxies internos. O tema escuro passa a ser aplicado por `theme.js` (sem scripts inline).
- A API corre com `WEB_CONCURRENCY` processos (2 por omissão).

### Notas
- Migração `0011`. Depois de atualizar, **todas as pessoas têm de voltar a iniciar sessão** (as sessões antigas não
  estavam registadas).
- A role da aplicação passa a poder ler `alembic_version` (só leitura, para a monitorização).
- Novas variáveis em `.env.example` (secção Fase 10). Nova dependência: `segno` (código QR, sem rede).

## [0.9.0] — 20/12/2026
### Adicionado (Fase 9)
- **Assistente de IA** (Inteligência Artificial › Assistente de IA): perguntas em linguagem natural sobre a empresa
  ativa, respondidas com 12 consultas predefinidas e validadas no backend (nunca SQL gerado pelo modelo). Cada
  resposta mostra as tabelas de dados usadas. Consultas diretas sem modelo.
- **Base de Conhecimento** com RAG local (PDF, DOCX, TXT, MD, CSV e texto), Qdrant + releitura com RLS; pesquisa
  para o Rafael em `GET /api/v1/agent/knowledge/search` (permissão `knowledge:read`).
- **Resumos e sugestões com aprovação humana**: resumo do contacto, follow-up (→ tarefa), resumo de reuniões
  (→ tarefas), respostas a avaliações Google (aprovação + publicação por administradores) e recomendações SEO.
- **Lead Scoring** configurável (regras + qualificação do agente), **Insights de IA**, **Monitorização de KPI** e
  página **Agentes Virtuais**.
- Configuração por empresa: ativar/desativar a IA e autorizar (ou não) um fornecedor externo.
- `docker-compose.gpu.yml` para o Ollama com GPU NVIDIA; guia `docs/ia.md`.

### Notas
- Migração `0010` (8 tabelas com RLS, pontuação detalhada nas oportunidades). O módulo `ia` é acrescentado às
  empresas Premium com módulos explícitos.
- O Qdrant passa a arrancar sempre; o Ollama pode correr no Windows (`OLLAMA_URL=http://host.docker.internal:11434`)
  ou em Docker (`--profile ai`). Instalar os modelos: `ollama pull qwen3:14b` e `ollama pull bge-m3`.
- Novas variáveis em `.env.example` (secção Fase 9). Novas dependências: `pypdf`, `python-docx`.

## [0.8.0] — 20/12/2026
### Adicionado (Fase 8)
- **Workflows visuais** (Automações › Workflows): editor com React Flow, blocos de gatilho, condição (Sim/Não,
  E/OU), ações e aguardar; 12 gatilhos e 13 ações; variáveis como `{{contact.name}}`; 9 modelos prontos;
  duplicar, ativar/desativar e histórico de execuções passo a passo.
- **Modo de teste** por omissão e **Testar agora** (simulação sem alterações). Produção só por administradores,
  com confirmação e auditoria. Email e WhatsApp seguem as regras da caixa de entrada (consentimento, exclusões,
  modo de teste do canal); webhooks assinados com HMAC e só para HTTPS público. Demonstração nunca envia.
- **Worker e fila persistente**: novo serviço `worker` no Docker; eventos guardados na base de dados; controlo de
  erros e prevenção de ciclos (mesma cadeia, máx. 5 encadeadas, 20 execuções/hora por registo).
- **Automações e alertas por coluna** no menu de cada coluna do Kanban; página **Follow-ups**.
- **Alertas de marketing** (gasto sem conversões, aumento do CPA, queda de tráfego, falha de sincronização) e
  alerta de **avaliação Google** negativa.
- **Centro de notificações** (sino no topo + página).
- **Relatórios agendados** (Relatórios › Relatórios agendados): PDF/Excel/CSV, diário/semanal/mensal, histórico de
  envios; email só em produção.
- **Sincronização automática** das estatísticas das newsletters.
- Guia `docs/automacoes.md`.

### Notas
- Migração `0009` (6 tabelas novas com RLS). O módulo «Automações» é acrescentado às empresas com plano Pro ou
  Premium; empresas «Sem restrições» já o têm.
- Novas variáveis (opcionais): `AUTOMATION_POLL_SECONDS`, `AUTOMATION_SCAN_INTERVAL_MINUTES`,
  `REPORT_SCHEDULE_INTERVAL_MINUTES`, `NEWSLETTER_SYNC_INTERVAL_MINUTES`.
- Após atualizar execute `docker compose up -d --build` (arranca também o serviço `worker`).

## [0.7.0] — 20/12/2026
### Adicionado (Fase 7)
- **Planos comerciais e módulos por cliente**: o Super Administrador escolhe Base, Pro, Premium ou Personalizado
  (módulos à medida) em Clientes › Plano e módulos. O cliente só vê no menu o que contratou e o servidor recusa o
  resto (403 `module_not_contracted`), incluindo API do Rafael, webhooks, formulários, tracking, mensagens da Meta e
  tarefas automáticas. Nenhum dado é apagado ao retirar um módulo. Empresas existentes ficam «Sem restrições».
- **Newsletters** (Marketing digital › Newsletters): ligações Brevo, Mailchimp e Klaviyo por chave de API cifrada;
  estatísticas de campanhas (enviados, entregues, aberturas, cliques, descadastros, devoluções, conversões e receita
  quando a plataforma as fornece) e listas; envio de contactos com consentimento para listas, em modo de teste por
  omissão; lista de exclusões com importação e exportação. O CRM nunca cria nem envia campanhas.
- **Infinity Response** (Administração › Infinity Response): API oficial HighLevel/LeadConnector com token de
  integração privada (importar e enviar contactos), CSV/Excel com mapeamento de colunas e webhook autorizado;
  estados das leads como etiquetas; sem duplicados nem ciclos de sincronização.
- **Anexos no Messenger e Instagram** a partir da caixa de entrada.
- Guia `docs/planos-newsletters-infinity.md`.

### Corrigido
- A lista de clientes e a edição de empresas mostravam/permitiam empresas fora do acesso do utilizador.

### Notas
- Migração `0008` (coluna `tenants.modules` e 7 tabelas novas com RLS). Sem novas variáveis de ambiente.
- Após atualizar execute `docker compose up -d --build`.

## [0.6.0] — 20/12/2026
### Adicionado (Fase 6)
- **Caixa de entrada omnicanal** em três painéis (lista e filtros · conversa e resposta · ficha com contacto,
  oportunidade, tags e outras conversas), com entradas por canal no menu: WhatsApp, Email, Facebook Messenger,
  Instagram e Chat do website.
- **Canais por empresa** (administradores): WhatsApp Business Cloud API, Messenger, Instagram Direct, email
  (SMTP/IMAP) e chat do website, com tokens cifrados, teste de ligação, sincronização de modelos e leitura de email.
- **Modo de teste por omissão**: as respostas ficam registadas e nada é enviado. A produção exige dados completos,
  teste de ligação e confirmação. Canais e conversas de demonstração nunca enviam.
- Regras das plataformas aplicadas no servidor: janela de 24 h e modelos aprovados (WhatsApp), `HUMAN_AGENT` até
  7 dias só para pessoas (Messenger/Instagram), consentimento para modelos de marketing, exclusão com «STOP».
- Atribuição, estados, notas internas, respostas rápidas (`/atalho`), anexos, pesquisa, mensagens por ler
  (refletidas nos cartões do Kanban), associação a oportunidades.
- **Webhook da Meta** (`/api/v1/public/meta/webhook`) com verificação e assinatura `X-Hub-Signature-256`,
  idempotente, estados de entrega e multimédia guardada em Documentos.
- **Chat do website** (`/api/v1/public/chat.js`): widget sem cookies, domínios autorizados e rate limiting.
- **Agentes virtuais**: transferir e assumir conversas; API `inbox:reply` para o Rafael listar, ler, responder
  (com as mesmas regras) e devolver conversas a um comercial.
- **Histórico de Comunicações** e separador **Conversas** na ficha do contacto (iniciar por WhatsApp ou email).
- Guia `docs/canais-comunicacao.md`.

### Notas
- Migração `0007` (5 tabelas novas, todas com RLS).
- Novas variáveis (opcionais): `META_WEBHOOK_VERIFY_TOKEN`, `EMAIL_POLL_INTERVAL_MINUTES`.
- A Meta só entrega mensagens num endereço público com HTTPS (Fase 10). Até lá, use o modo de teste e a demonstração.
- Após atualizar execute `docker compose up -d --build`.


## [0.5.0] — 19/12/2026
### Adicionado (Fase 5)
- **Ligações diretas às APIs oficiais**, por empresa, com OAuth (Google e Meta): sem intermediários. Tokens cifrados,
  `state` de uso único com PKCE, renovação automática e aviso "requer nova autorização".
- **Integrações**: estado da configuração de cada plataforma, URI de redirecionamento a registar, contas ligadas,
  recursos descobertos (GA4, Google Ads incluindo contas geridas pela MCC, Search Console, Business Profile, contas de
  anúncios Meta, páginas e Instagram) a escolher por empresa, "Sincronizar agora" e registo de sincronizações.
- **Marketing digital**: páginas Marketing Overview, Google Analytics, Google Ads, Meta Ads, Search Console e SEO,
  Google Business Profile (com avaliações) e Facebook e Instagram (seguidores). CPL calculado com as leads do CRM.
- Sincronização automática (6 h, últimos 30 dias) num ciclo em segundo plano com bloqueio no Redis.
- **Conversões em produção**: envio real para o Google Ads (`uploadClickConversions`) e Meta Conversions API, com
  validação do que falta, confirmação, fila, 5 tentativas e resposta guardada; código de evento de teste da Meta.
- **O meu calendário**: reuniões do CRM copiadas para o Google Calendar ou Outlook de cada comercial, sem convidados.
- Guia `docs/ligacoes-plataformas.md` (Google Cloud, developer token do Google Ads, Business Profile, Meta, Azure).

### Alterado
- O Windsor.ai sai do plano: os dados vêm diretamente das plataformas.
- O catálogo de integrações passa para `GET /api/v1/integrations/catalog` e mostra Pendente / Disponível / Ligada.
- Eliminar uma reunião sincronizada retira-a logo do calendário.

### Notas
- Migração `0006` (9 tabelas novas, todas com RLS). Nova dependência `httpx`.
- Novas variáveis (todas opcionais, ver `.env.example`): `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_LOGIN_CUSTOMER_ID`, `META_APP_ID`, `META_APP_SECRET`,
  `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, intervalos de sincronização e versões das APIs.
- Após atualizar execute `docker compose up -d --build`.


## [0.4.0] — 19/12/2026
### Adicionado (Fase 4)
- **Tracking e UTMs**: script próprio (`/api/v1/public/track.js`) para colocar no site ou no GTM; regista UTMs,
  gclid/gbraid/wbraid, fbclid, página de entrada e referência (primeira e última origem, 90 dias). Respeita o
  consentimento (Consent Mode ou `dxTrack('consent', …)`) e os domínios autorizados.
- **Formulários**: construtor de formulários alojados com consentimento RGPD, anti-spam, iframe/script de
  incorporação, UTMs automáticas, funil/coluna de destino e distribuição rotativa por comerciais.
- **Rafael IA**: API própria com chaves por empresa e permissões, registo de ações, conversas e "assumir conversa"
  na ficha do contacto (o agente fica em pausa e não pode mover nem encaminhar o contacto).
- **Conversões offline**: Google Ads e Meta CAPI preparadas em modo de teste (consentimento, deduplicação, hash),
  com pré-visualização e registo de eventos. Não é enviado nada às plataformas.
- **Propostas**: numeração `PROP-AAAA-NNNN`, linhas com desconto e IVA, estados, PDF e duplicação.
- **Documentos**: carregamento seguro na ficha do contacto, da empresa e da oportunidade; tipo de campo
  personalizado "Ficheiros".
- Ficha da lead: separadores Documentos e Propostas funcionais, atribuição first/last touch, novos eventos no histórico.

### Alterado
- Google Calendar/Outlook passam para a Fase 5 (continuam pendentes de credenciais OAuth).
- Nomes dos administradores demo deixam de ficar cortados (efeito após repor os dados de demonstração).

### Notas
- Migração `0005` (10 tabelas novas, todas com RLS) e novo volume `uploads`; variável opcional `MAX_UPLOAD_MB`.
- Após atualizar execute `docker compose up -d --build`. As cópias de segurança passam a incluir os documentos.


## [0.3.0] — 19/12/2026
### Adicionado (Fase 3)
- **Tarefas**: tipos tarefa/chamada/email/lembrete, prioridade, data limite (hora de Lisboa), responsável, ligação a
  contacto e oportunidade, recorrência diária/semanal/mensal (ao concluir cria a próxima), filtros e contadores.
- **Reuniões e Calendário**: vistas Diária, Semanal, Mensal e Agenda; estados agendada/realizada/cancelada/falta;
  exportação `.ics` para Google Calendar ou Outlook. Sincronização direta fica pendente de credenciais.
- **Ficha da lead**: separadores Tarefas e Reuniões funcionais; o histórico regista tarefas e reuniões.
- **Relatórios**: construtor com indicadores, gráficos, tabelas, comentários, logótipo, vários clientes e comparação
  de períodos; templates guardados (criar, duplicar, eliminar); exportação PDF, Excel e CSV (auditada, protegida
  contra injeção de fórmulas). Dados demo assinalados no PDF.
- **Business Intelligence**: Objetivos (empresa ou comercial), Comparação de períodos (anterior, homóloga ou
  personalizada), Rentabilidade por campanha/origem e página Vendas.
- **Dashboard**: filtro por estado da lead; o KPI Reuniões passa a contar as reuniões registadas; novos KPIs
  Reuniões realizadas e Tarefas em atraso; widgets Objetivos, Agenda e Distribuição de oportunidades.

### Alterado
- Propostas, Documentos e tipo de campo "Ficheiros" passam para a Fase 4; envio agendado de relatórios para a Fase 8.
- ROAS apresentado com vírgula decimal.

### Notas
- Nova dependência `reportlab` e migração `0004`; após atualizar execute `docker compose up -d --build`.


## [0.2.0] — 19/12/2026
### Adicionado (Fase 2)
- **Empresas (contas B2B)**: lista com pesquisa, filtro por setor, totais (contactos, pipeline aberto, vendas
  ganhas) e ficha com separadores Geral, Contactos e Oportunidades. Os contactos existentes foram agrupados
  automaticamente pelo nome da empresa (migração `0003`); leads novas com `company_name` são ligadas sozinhas.
- **Campos personalizados** para contactos, empresas e oportunidades: texto, texto longo, número, moeda, data,
  lista, seleção múltipla, checkbox, URL e fórmulas controladas (só + − × ÷ sobre campos numéricos, sem
  execução de código). Criar, editar, ordenar (arrastar), ocultar, arquivar e repor; obrigatoriedade validada
  no servidor; campos de oportunidade podem ficar restritos a um funil.
- **Importação CSV/Excel** de contactos com mapeamento de colunas, simulação obrigatória antes de importar,
  criação opcional de oportunidades num funil/coluna e relatório de erros por linha.
- **Exportação CSV/Excel** de contactos, empresas e oportunidades (protegida contra injeção de fórmulas e auditada).
- **Ficha da lead com 12 separadores** (Informação Geral, Histórico, Conversas, Oportunidades, Tarefas, Reuniões,
  Documentos, Propostas, Vendas, IA, Origem e Atribuição, Consentimentos). Os separadores de módulos futuros
  indicam a fase prevista, sem botões simulados.
- **Kanban**: vistas Tabela e Calendário (data prevista de fecho ou próxima ação), permissões por funil
  (toda a equipa ou utilizadores selecionados), responsável automático por coluna, campos personalizados nos
  cartões e no editor da oportunidade, data prevista de fecho e próxima ação editáveis.

### Notas
- Nova dependência `openpyxl`; após atualizar execute `docker compose up -d --build` (a migração corre sozinha).


## [0.1.1] — 19/12/2026
### Corrigido
- Backend não arrancava no Windows ("exec docker-entrypoint.sh: no such file or directory"): os scripts
  ficavam com fins de linha CRLF. Adicionado `.gitattributes` (LF para scripts e ficheiros dos contentores)
  e o Dockerfile remove `\r` do entrypoint.

## [0.1.0] — 19/12/2026
### Adicionado
- Fase 1 completa e primeira versão funcional: autenticação, multiempresa com Row Level Security, dashboard
  personalizável, leads, contactos, oportunidades, funis Kanban totalmente editáveis, gerador de webhooks com
  idempotência e deduplicação, integração de entrada com o Rafael, auditoria, dados de demonstração,
  Docker Compose, instaladores, cópias de segurança e CI.
