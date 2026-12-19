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

## Próximos passos
- [ ] (F2) Empresas (contas B2B), campos personalizados, importação CSV/Excel, exportação
- [ ] (F2) Permissões por funil
- [ ] (F3) Tarefas, reuniões, calendário (vistas diária/semanal/mensal/agenda), vista de calendário no Kanban
- [ ] (F3) Construtor de relatórios, exportação PDF/Excel/CSV
- [ ] (F4) Script de tracking (GTM + consentimento), API do Rafael para mover cartões/criar tarefas/pausar respostas
- [ ] (F4) Google Ads Offline Conversions e Meta CAPI em modo de teste
- [ ] (F5) Conectores GA4, Google Ads (MCC, leitura), Meta, Search Console, GBP + alertas
- [ ] (F6) Caixa de entrada omnicanal e WhatsApp Business Cloud API
- [ ] (F7) Infinity Response (aguarda documentação oficial), Brevo/Mailchimp/Klaviyo, Windsor.ai
- [ ] (F8) Workflows visuais, workers e filas persistentes, notificações
- [ ] (F9) Assistente Ollama com ferramentas de consulta validadas, RAG, insights
- [ ] (F10) 2FA, recuperação de palavra-passe por email, exportação/eliminação RGPD, políticas de retenção, testes E2E, HTTPS
