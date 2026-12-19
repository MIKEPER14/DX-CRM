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
- [ ] Google Calendar e Outlook: conectores criados, pendentes de credenciais OAuth (passa para a Fase 5)

## Próximos passos
- [ ] (F5) Sincronização com Google Calendar e Outlook (conectores criados, pendentes de credenciais OAuth)
- [ ] (F5) Envio real das conversões offline (Google Ads API e Meta CAPI) quando houver credenciais
- [ ] (F8) Automações por coluna e alertas configuráveis
- [ ] (F8) Envio agendado de relatórios por email (precisa de workers e envio autorizado de emails)
- [ ] (F5) Conectores GA4, Google Ads (MCC, leitura), Meta, Search Console, GBP + alertas
- [ ] (F6) Caixa de entrada omnicanal e WhatsApp Business Cloud API
- [ ] (F7) Infinity Response (aguarda documentação oficial), Brevo/Mailchimp/Klaviyo, Windsor.ai
- [ ] (F8) Workflows visuais, workers e filas persistentes, notificações
- [ ] (F9) Assistente Ollama com ferramentas de consulta validadas, RAG, insights
- [ ] (F10) Publicação do tracking e dos formulários na Internet (PUBLIC_BASE_URL com HTTPS); até lá só funcionam no computador local
- [ ] (F10) 2FA, recuperação de palavra-passe por email, exportação/eliminação RGPD, políticas de retenção, testes E2E, HTTPS
