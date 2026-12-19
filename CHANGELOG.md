# Changelog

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
