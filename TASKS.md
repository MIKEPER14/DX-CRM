# TASKS.md — Progresso

Legenda: [x] concluído e testado · [ ] por fazer · (Fn) fase prevista

## Fase 1 — Fundações ✅
- [x] Estrutura do repositório, Docker Compose (PostgreSQL, Redis, backend, frontend; Qdrant/Ollama em perfil `ai`)
- [x] Migrações Alembic e Row Level Security em todas as tabelas multiempresa (testado: leitura e escrita entre empresas recusadas pela BD)
- [x] Autenticação por cookie httpOnly, CSRF, rate limiting de login, terminar todas as sessões, alteração de palavra-passe
- [x] Perfis: Super Administrador, Gestor de Conta DX (clientes atribuídos), Administrador do Cliente, Comercial (só as suas oportunidades), Consulta (só leitura)
- [x] Identidade visual (laranja/preto), sidebar recolhível, modo claro/escuro, responsivo, pesquisa global
- [x] Menu completo; módulos futuros mostram "Módulo ainda não disponível" sem botões falsos
- [x] Auditoria de ações sensíveis
- [x] Instaladores Windows/Linux, scripts de atualização, cópia de segurança e reposição
- [x] CI GitHub Actions

## Primeira versão funcional ✅
- [x] Dashboard com widgets (adicionar, remover, redimensionar, arrastar, vários dashboards guardados)
- [x] Filtros globais (períodos, comparação anterior/homóloga, funil, origem, campanha, plataforma, comercial)
- [x] Indicadores comerciais e de marketing clicáveis (abrem as leads/oportunidades de origem)
- [x] Gráficos: leads diárias, vendas mensais, investimento vs receita, origem, campanha, canal, funil, comerciais, plataformas
- [x] Leads (lista, filtros, paginação, criação manual), Contactos, Oportunidades
- [x] Ficha da lead: Geral, Oportunidades, Histórico, Origem e Atribuição, IA, Consentimentos
- [x] Funis: criar, renomear, duplicar, arquivar, definir principal, campos visíveis nos cartões
- [x] Colunas: criar, editar nome/cor/probabilidade/tempo máximo/campos obrigatórios/motivos de perda, significado interno (aberta/ganha/perdida), duplicar, reordenar (arrastar), arquivar com transferência obrigatória
- [x] Kanban: arrastar entre colunas, mover por menu, validação de campos obrigatórios, reversão em erro, conflito de versões, indicadores por coluna, pesquisa e filtros, vista de lista com movimentação em massa (pré-visualização + confirmação)
- [x] Gerador de webhooks: funil/coluna de destino, tags, mapeamento, atribuição rotativa, token encriptado, teste sem gravação, registos, idempotência, deduplicação de contactos e oportunidades
- [x] Receção de leads qualificadas pelo Rafael (campos de qualificação, lead scoring)
- [x] Dados de demonstração identificados e removíveis

## Fase 2 — Leads, contactos, empresas, campos personalizados e Kanban ✅
- [x] Empresas (contas B2B): lista, ficha, totais, ligação de contactos, agrupamento automático dos contactos existentes
- [x] Campos personalizados (contactos, empresas, oportunidades): 10 tipos incluindo fórmulas controladas; criar, editar, ordenar, ocultar, arquivar
- [x] Importação CSV/Excel com mapeamento, simulação e relatório de erros; exportação CSV/Excel
- [x] Ficha da lead com os 12 separadores do PROMPT MASTER (módulos futuros identificados com a fase)
- [x] Kanban: vistas Tabela e Calendário, permissões por funil, responsável automático por coluna, campos personalizados nos cartões
- [x] Testes: 13 testes novos (isolamento RLS das novas tabelas, validação, fórmulas, permissões, importação/exportação)

## Fase 3 — Dashboard comercial, indicadores, gráficos, filtros e relatórios ✅
- [x] Tarefas (tarefa, chamada, email, lembrete) com prioridade, responsável, ligação a contacto/oportunidade, recorrência diária/semanal/mensal e filtros (em atraso, hoje, semana)
- [x] Reuniões com estado (agendada, realizada, cancelada, falta), resultado e exportação .ics (Google Calendar/Outlook)
- [x] Calendário com vistas Diária, Semanal, Mensal e Agenda (hora de Lisboa)
- [x] Separadores Tarefas e Reuniões da ficha da lead; histórico regista tarefas e reuniões
- [x] Construtor de relatórios: indicadores, gráficos, tabelas, comentários, logótipo, vários clientes, comparação de períodos, templates guardados; exportação PDF, Excel e CSV
- [x] Objetivos (empresa ou comercial; mês/trimestre/ano) com progresso calculado a partir do CRM
- [x] Comparação de períodos (anterior, homólogo ou personalizado), Rentabilidade por campanha/origem, página Vendas
- [x] Dashboard: filtro por estado da lead, KPI de reuniões a partir das reuniões registadas, reuniões realizadas, tarefas em atraso, widgets de objetivos, agenda e distribuição de oportunidades
- [x] Testes: 12 testes novos de backend (RLS das 4 novas tabelas, permissões, recorrência com mudança de hora, .ics, exportações, logótipos inválidos, relatórios multicliente) + teste E2E no browser

## Fase 4 — Webhooks, formulários, tracking, UTMs e integração com o Rafael ✅
- [x] Script de tracking próprio (`track.js`): UTMs, gclid/gbraid/wbraid, fbclid, página de entrada, referência, primeira e última origem; compatível com GTM e Consent Mode; nada é guardado sem consentimento e os click IDs exigem consentimento de publicidade
- [x] Visitas ligadas à lead quando o formulário é enviado (campo oculto `dx_visitor_id`); atribuição first/last touch na ficha
- [x] Formulários alojados (construtor, campos, consentimento RGPD, anti-spam, domínios autorizados, iframe/script com ajuste de altura, UTMs automáticas, distribuição rotativa)
- [x] API do Rafael (`/api/v1/agent`) com chaves por empresa (só o hash é guardado), 10 permissões, registo de todas as ações (incluindo recusadas) e "assumir conversa" pelos comerciais (o agente fica em pausa; mover/encaminhar bloqueados)
- [x] Google Ads Offline Conversions e Meta CAPI em **modo de teste**: eventos "qualificada" e "ganha", consentimento obrigatório, deduplicação, hash SHA-256 dos dados pessoais, pré-visualização; produção recusada até haver credenciais (Fase 5)
- [x] Propostas com numeração anual, linhas, descontos, IVA (0/6/13/23 %), estados, PDF, duplicação; separador Propostas da ficha
- [x] Documentos (upload seguro: extensões permitidas confirmadas pelo conteúdo, 15 MB, download como anexo) na ficha do contacto, da empresa e da oportunidade; tipo de campo personalizado "Ficheiros"
- [x] Testes: 6 testes novos de backend (tracking, formulários, API do Rafael, conversões, propostas, documentos, RLS das 10 novas tabelas) + teste E2E no browser
- [x] Google Calendar e Outlook: passam para a Fase 5 (concluído aí)

## Fase 5 — Ligações diretas: Google Analytics, Google Ads, Meta, Search Console, Business Profile ✅
- [x] Ligações OAuth diretas por empresa (Google e Meta), sem intermediários; o Windsor.ai deixa de fazer parte do plano
- [x] Tokens cifrados (Fernet), `state` de uso único com 10 minutos e PKCE, renovação automática (Google/Microsoft), estado "requer nova autorização" quando a plataforma recusa
- [x] Descoberta de recursos: propriedades GA4, contas Google Ads (incluindo contas geridas pela MCC configurada), sites do Search Console, fichas do Business Profile, contas de anúncios Meta, páginas do Facebook e contas de Instagram; ficam desativadas até o administrador as escolher
- [x] Sincronização (manual e automática a cada 6 h, 30 dias): GA4 por canal, Google Ads e Meta Ads por campanha/dia, Search Console (totais e pesquisas), Business Profile (métricas e avaliações), seguidores Facebook/Instagram; registo de sincronizações e erros legíveis
- [x] Páginas: Marketing Overview, Google Analytics, Google Ads, Meta Ads, Search Console e SEO, Google Business Profile, Facebook e Instagram (sem ligação mostram "não ligado", nunca números inventados; CPL calculado com as leads reais do CRM)
- [x] Envio real das conversões offline (Google Ads `uploadClickConversions` com partial failure) e Meta Conversions API (token por empresa, código de evento de teste) atrás do modo de produção, com validação do que falta, confirmação, fila, 5 tentativas e resposta guardada
- [x] Sincronização CRM → Google Calendar / Outlook por comercial, sem convidados (nunca envia convites); reuniões canceladas ou eliminadas saem do calendário
- [x] Guia `docs/ligacoes-plataformas.md` (Google Cloud, developer token, Business Profile, Meta, Azure)
- [x] Testes: 9 testes novos com as plataformas simuladas (nenhum pedido real), RLS das 9 novas tabelas + teste E2E no browser
- [ ] Pendente de credenciais: preencher o `.env` segundo o guia e autorizar as contas de cada cliente

## Fase 6 — Caixa de entrada omnicanal ✅
- [x] Arquitetura modular de canais (WhatsApp Business Cloud API, Facebook Messenger, Instagram Direct, email SMTP/IMAP, chat do website), por empresa, com segredos cifrados
- [x] Caixa de entrada em três painéis: lista com pesquisa e filtros, conversa com resposta, ficha com contacto, oportunidade, tags e outras conversas; entradas por canal no menu
- [x] Atribuição, estados, notas internas, respostas rápidas (`/atalho`), modelos do WhatsApp com variáveis, anexos (WhatsApp, email, chat), mensagens por ler (também no Kanban), pesquisa
- [x] Regras das plataformas: janela de 24 h e modelos aprovados no WhatsApp, `HUMAN_AGENT` até 7 dias no Messenger/Instagram, consentimento para modelos de marketing, «STOP» marca exclusão
- [x] Modo de teste por omissão (nada é enviado); produção só com dados completos, teste de ligação e confirmação; demo nunca envia
- [x] Webhook da Meta com verificação e assinatura `X-Hub-Signature-256`, idempotente, estados de entrega, multimédia descarregada para Documentos
- [x] Email: leitura IMAP só de leitura (ponto de partida na 1.ª leitura), respostas SMTP encadeadas
- [x] Chat do website: widget sem cookies, domínios autorizados, rate limiting, lead criada quando o visitante deixa email/telefone
- [x] Mensagens de desconhecidos criam contacto, lead e oportunidade (configurável por canal: funil e fase)
- [x] Agente virtual: transferir/assumir conversa, API `inbox:reply` (listar, ler, responder com as mesmas regras, devolver a um comercial)
- [x] Histórico de Comunicações e separador «Conversas» na ficha do contacto (com início de conversa por WhatsApp/email)
- [x] Dados de demonstração: canais, conversas, respostas rápidas e modelos (marcados DEMO)
- [x] Testes: 7 testes novos (plataformas e SMTP/IMAP simulados), RLS das 5 novas tabelas + teste E2E no browser
- [ ] Pendente de credenciais e publicação: `META_WEBHOOK_VERIFY_TOKEN`, tokens dos canais e endereço público (Fase 10) para a Meta entregar mensagens

## Fase 7 — Planos por cliente, newsletters, Infinity Response e restantes integrações ✅
- [x] Planos comerciais (Base, Pro, Premium, Personalizado) e módulos por empresa, geridos só pelo Super Administrador; empresas antigas ficam «Sem restrições»
- [x] Bloqueio no servidor (403 `module_not_contracted`) em todas as rotas dos módulos, na API do Rafael, nos webhooks, formulários, tracking, mensagens da Meta e nas tarefas automáticas; menu, rotas e separadores da ficha filtrados no frontend; auditoria das alterações
- [x] Correção: a lista de clientes e a edição de empresas ficam limitadas às empresas a que o utilizador tem acesso
- [x] Newsletters: ligações Brevo, Mailchimp e Klaviyo (chave de API cifrada), estatísticas das campanhas e listas (só leitura), envio de contactos com consentimento para listas (modo de teste por omissão), lista de exclusões com importação/exportação
- [x] Infinity Response: API oficial HighLevel/LeadConnector (pesquisa e upsert de contactos), importação/exportação CSV/Excel com mapeamento de colunas, webhook autorizado, mapeamento de estados para etiquetas, sem duplicados nem ciclos
- [x] Anexos no Messenger e Instagram (upload + `attachment_id`, limites oficiais validados também em teste)
- [x] Dados de demonstração: campanhas, listas e exclusões (DEMO), planos Base e Pro em duas empresas demo
- [x] Testes: 7 testes novos (APIs simuladas), RLS das 7 novas tabelas + teste E2E no browser
- [ ] Pendente de credenciais: chaves de API das plataformas de newsletter e token de integração privada da Infinity Response de cada cliente; o webhook da Infinity Response precisa de endereço público (Fase 10)

## Fase 8 — Automações comerciais, workflows visuais, workers e notificações ✅
- [x] Editor visual de workflows (React Flow) com blocos ligados: gatilho, condição Sim/Não (E/OU), ações e aguardar; validação do desenho no servidor (um gatilho, sem ciclos, máx. 60 blocos)
- [x] 12 gatilhos (nova lead, coluna, tempo máximo na coluna, mensagem, lead scoring, reunião, proposta, ganho, perdido, ausência de resposta, avaliação Google, alerta de marketing), condições por valor, origem, campanha, tag, comercial, data, horário, estado, coluna, consentimento…
- [x] 13 ações: tarefa, notificação, email e WhatsApp autorizados (regras da caixa de entrada), agente virtual, tags, responsável, mover cartão, atualizar campo, webhook assinado (HMAC, só HTTPS público), aguardar, criar oportunidade
- [x] Modo de teste por omissão (ações externas simuladas), «Testar agora», passagem a produção só por administradores com confirmação e auditoria; demonstração nunca envia
- [x] Fila persistente na base de dados + serviço `worker` no Docker; histórico de execuções passo a passo, cancelamento de esperas, controlo de erros com notificação aos administradores
- [x] Prevenção de ciclos: o workflow não volta a correr na mesma cadeia, máx. 5 automações encadeadas, 80 passos, 20 execuções/hora por registo
- [x] Automações e alertas por coluna do Kanban (modelos «ao entrar, criar tarefa» e «tempo máximo excedido»), página Follow-ups e 9 modelos prontos
- [x] Alertas de marketing com dados reais das plataformas (gasto sem conversões, aumento do CPA, queda de tráfego, falha de sincronização) e alerta de avaliação Google negativa
- [x] Centro de notificações (sino + página), por utilizador
- [x] Relatórios agendados (PDF/Excel/CSV; diário, semanal, mensal) com histórico de envios; email só em produção por um canal de email em produção
- [x] Sincronização automática das estatísticas das newsletters (12 em 12 horas)
- [x] Módulo «Automações» nos planos Pro e Premium (migração `0009`)
- [x] Testes: 16 testes novos, RLS das 6 novas tabelas + teste E2E no browser (10/10)

## Fase 9 — Inteligência Artificial local e Business Intelligence ✅
- [x] Cliente de IA local (Ollama) com alternativa compatível com OpenAI; fornecedor externo só com autorização por empresa; IA desligável por empresa
- [x] Assistente de dados em linguagem natural com 12 consultas predefinidas e validadas no backend (sem SQL livre), RLS da empresa ativa, conversas privadas por utilizador e tabelas «Dados do CRM» em cada resposta
- [x] Consultas diretas (funcionam sem modelo)
- [x] Base de Conhecimento (texto, PDF, DOCX, TXT, MD, CSV) com RAG: embeddings locais, Qdrant filtrado por empresa + releitura com RLS; pesquisa para o Rafael (`knowledge:read`)
- [x] Resumo do contacto, sugestão de follow-up (→ tarefa ou notas) e resumo de reuniões (→ resultado e tarefas), sempre com revisão humana
- [x] Respostas a avaliações Google: rascunho → aprovação → publicação só por administradores (API oficial), nunca em demonstração
- [x] Recomendações SEO baseadas exclusivamente nos dados do Search Console
- [x] Lead Scoring configurável por empresa (regras + qualificação do Rafael), histórico de alterações e gatilho de workflows
- [x] Insights diários por regras (leads, tempo de resposta, leads por contactar, risco, tarefas, conversão, CPL, melhor campanha, avaliações) + resumo executivo pelo modelo
- [x] Monitorização de KPI com limites e notificação aos administradores
- [x] Página Agentes Virtuais (visão geral das chaves, ações e leads por agente)
- [x] Docker: Qdrant sempre ativo; Ollama em Docker (perfil `ai`, override de GPU) ou nativo no Windows (`host.docker.internal`)
- [x] Módulo «Inteligência Artificial local» no plano Premium (migração `0010`, 8 tabelas novas com RLS)
- [x] Testes: 15 testes de backend com Ollama/Qdrant simulados + 3 de frontend + teste E2E no browser (13/13, modelo simulado)

## Fase 10 — Segurança, RGPD, otimização, testes e preparação para produção ✅
- [x] 2FA TOTP (QR, chave manual, 10 códigos de recuperação de uso único, segredo cifrado, sem reutilização de códigos); login em dois passos; desativar/regenerar com palavra-passe + código
- [x] 2FA obrigatória por perfil (`MFA_REQUIRED_ROLES`): ecrã de configuração e bloqueio no servidor até estar ativa
- [x] Sessões individuais: lista por utilizador (navegador, IP, última atividade), terminar uma ou todas, fim por inatividade; logout invalida o cookie no servidor
- [x] Bloqueio de conta após tentativas falhadas (palavra-passe e código 2FA), desbloqueio pelo administrador, eventos auditados
- [x] Recuperação de palavra-passe: «Esqueci-me» com resposta genérica e email (SMTP opcional), ligação gerada pelo administrador, token de uso único guardado em hash
- [x] Página Segurança (utilizadores, 2FA, sessões, bloqueios, ações, eventos, «Preparação para produção», regras em vigor) e página Permissões (matriz por perfil)
- [x] RGPD: exportação JSON dos dados de um contacto, eliminação/anonimização com confirmação e registo, políticas de retenção por empresa (desligadas por omissão, com simulação), retenção da auditoria; tarefa diária no worker
- [x] Monitorização do sistema (BD, Redis, worker, Qdrant, Ollama, filas, sessões, cópias de segurança)
- [x] Cópias automáticas diárias (serviço `backup`: base de dados + documentos, retenção, estado) e `restore.ps1`/`restore.sh` com documentos; reposição testada numa BD limpa
- [x] Endurecimento: Content-Security-Policy, Permissions-Policy, HSTS com HTTPS, `no-store` na API, IP real só de proxies internos, gzip, `index.html` sem cache, uvicorn com vários processos
- [x] Publicação (só configuração): Caddy com HTTPS automático (`--profile proxy`) e Cloudflare Tunnel (`--profile tunnel`); configurações validadas (`caddy validate`, `nginx -t`, `docker compose config`)
- [x] Migração `0011` (2 tabelas novas com RLS + sessões e redefinições); versão 1.0.0
- [x] Testes: 22 testes de backend novos + 2 de frontend + E2E no browser com a CSP de produção (11/11, incluindo 2FA obrigatória)
- [x] Documentação: docs/seguranca.md, docs/backups.md, docs/publicacao.md; manuais de instalação, utilização e arquitetura atualizados

## Próximos passos
- [ ] Instalar os modelos (`ollama pull qwen3:14b`, `ollama pull bge-m3`) e validar a qualidade das respostas com dados reais
- [ ] Preencher no `.env` as credenciais pendentes (Google, Meta, Microsoft, SMTP, tokens dos canais) — ver docs/ligacoes-plataformas.md e docs/seguranca.md
- [ ] Decidir a publicação (domínio + Caddy, ou Cloudflare Tunnel), ativar `MFA_REQUIRED_ROLES` e seguir docs/publicacao.md
- [ ] Copiar a pasta `backups/` regularmente para fora do computador (disco externo, NAS ou nuvem)
