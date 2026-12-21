# Segurança e RGPD

Guia da Fase 10: autenticação de dois fatores, sessões, bloqueio de contas, recuperação de palavra-passe,
privacidade (RGPD) e verificação antes de publicar o CRM.

## Antes de entrar em produção

A página **Administração › Segurança** mostra a lista «Preparação para produção». Para ficar tudo a verde, no
ficheiro `.env`:

| Variável | Valor recomendado | Porquê |
|---|---|---|
| `ENVIRONMENT` | `production` | Desativa comportamentos de desenvolvimento |
| `PUBLIC_BASE_URL` | `https://crm.seudominio.pt` | Ligações de formulários, tracking, OAuth e recuperação de palavra-passe |
| `COOKIE_SECURE` | `true` | O cookie de sessão só circula por HTTPS |
| `MFA_REQUIRED_ROLES` | `super_admin,account_manager,client_admin` | 2FA obrigatória para quem administra |
| `SMTP_HOST`, `SMTP_FROM`… | o servidor de email da DX | Envio do email «Esqueci-me da palavra-passe» |
| `LOGIN_LOCKOUT_ATTEMPTS` | `8` (por omissão) | Bloqueio temporário após tentativas falhadas |

Depois de alterar o `.env`: `docker compose up -d` (recria os serviços com os novos valores).

## Autenticação de dois fatores (2FA)

- Cada pessoa ativa em **Configurações › Autenticação de dois fatores**: lê o código QR com uma aplicação
  (Google Authenticator, Microsoft Authenticator, 1Password…), confirma com o código de 6 dígitos e guarda os
  **10 códigos de recuperação** (cada um serve uma vez, para quando perder o telemóvel).
- Com 2FA ativa, o início de sessão pede o código depois da palavra-passe. O mesmo código não pode ser usado duas vezes.
- Os perfis em `MFA_REQUIRED_ROLES` não conseguem usar o CRM até ativarem a 2FA (aparece o ecrã de configuração)
  e não a podem desativar.
- O segredo TOTP fica cifrado (`ENCRYPTION_KEY`); dos códigos de recuperação só se guardam hashes.
- Telemóvel e códigos perdidos: um administrador usa **Segurança › Ações › Repor 2FA**; a pessoa volta a configurar.

## Sessões

- Cada início de sessão fica registado (navegador, IP, hora). Em **Configurações › Sessões ativas** cada pessoa vê
  os seus dispositivos e termina os que não reconhece; os administradores fazem o mesmo em **Segurança**.
- A sessão termina após `SESSION_IDLE_MINUTES` sem atividade (120 por omissão) e, no máximo, após `SESSION_MINUTES`.
- Alterar ou redefinir a palavra-passe, ativar a 2FA, desativar um utilizador ou repor a 2FA terminam as outras sessões.
- Terminar sessão invalida o cookie no servidor: mesmo copiado, deixa de funcionar.

## Bloqueio e limites

- Após `LOGIN_LOCKOUT_ATTEMPTS` palavras-passe erradas, a conta fica bloqueada `LOGIN_LOCKOUT_MINUTES` minutos.
  O administrador pode desbloquear em **Segurança**. Os códigos 2FA errados contam para o mesmo limite.
- Limites por IP e por email no login, no passo 2FA, na recuperação e na redefinição de palavra-passe.

## Recuperação de palavra-passe

- **Esqueci-me da palavra-passe** no ecrã de entrada: a resposta é sempre a mesma (não revela se o email existe).
  Com SMTP configurado, é enviada uma ligação de uso único válida `PASSWORD_RESET_MINUTES` minutos. Contas de
  demonstração nunca recebem emails.
- Sem SMTP: o administrador usa **Segurança › Ações › Gerar ligação de redefinição** e entrega-a por um canal seguro.
- Só o hash do token é guardado. A redefinição termina todas as sessões e desbloqueia a conta.

## Permissões

**Administração › Permissões** mostra o que cada perfil pode fazer, tal como é aplicado no servidor (e, no
isolamento entre empresas, pela própria base de dados com Row Level Security).

## RGPD

### Pedidos dos titulares
Na ficha do contacto, separador **Consentimentos** (administradores):
- **Exportar dados (RGPD)** — ficheiro JSON com o contacto, leads, oportunidades, histórico, tarefas, reuniões,
  propostas, conversas e mensagens, documentos (metadados), origens de tracking, conversões e consentimento.
- **Eliminar dados pessoais** — exige motivo e a palavra ELIMINAR. Apaga nome, email, telefones, NIF, notas,
  campos personalizados, mensagens, ficheiros, origens de tracking, sugestões de IA e ligações a sistemas externos;
  limpa textos livres de leads, tarefas, reuniões e automações. As oportunidades e os valores mantêm-se para os
  relatórios, sem identificar a pessoa. As listas de exclusão de newsletters mantêm-se, para que a pessoa não
  volte a ser contactada. Fica registado em **Privacidade e RGPD › Registo de eliminações** e na auditoria (sem
  os dados apagados).

### Políticas de retenção
Em **Administração › Privacidade e RGPD**, por empresa e **desligadas por omissão**:

| Política | Mínimo |
|---|---|
| Pedidos recebidos por webhook | 30 dias |
| Visitas do tracking | 30 dias |
| Histórico das automações | 30 dias |
| Ações dos agentes (API do Rafael) | 30 dias |
| Anonimizar contactos sem atividade e sem oportunidades abertas | 6 meses |

**Simular** mostra quantos registos seriam tratados, sem alterar nada. Depois de guardadas, o worker aplica-as
uma vez por dia (`PRIVACY_RETENTION_INTERVAL_MINUTES`). Contactos de demonstração nunca são tratados.
O registo de auditoria tem a sua própria retenção global (`AUDIT_RETENTION_DAYS`, mínimo efetivo de 180 dias).

## Proteções técnicas (resumo)

- Palavras-passe com bcrypt; cookie `httpOnly`, `SameSite=Strict` e `Secure` com HTTPS; proteção CSRF por cabeçalho.
- Content-Security-Policy, `X-Frame-Options`, `Permissions-Policy`, `Referrer-Policy`, HSTS com HTTPS e
  `Cache-Control: no-store` nas respostas da API.
- Credenciais das integrações cifradas; webhooks com token e assinatura (Meta `X-Hub-Signature-256`).
- O modelo de IA nunca executa SQL; os agentes só acedem por API, com chaves e permissões.
- PostgreSQL, Redis, Qdrant e Ollama nunca publicam portas; ver [publicacao.md](publicacao.md) e [backups.md](backups.md).
