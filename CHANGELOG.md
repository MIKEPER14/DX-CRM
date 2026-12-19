# Changelog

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
