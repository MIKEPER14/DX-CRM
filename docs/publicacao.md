# Publicação na Internet (HTTPS)

Por omissão o DX-CRM só está acessível neste computador (`http://localhost:3000`). Publicar é necessário para:
formulários e tracking nos websites dos clientes, chat do website, webhooks da Meta e da Infinity Response,
e acesso fora do escritório. **Nada é publicado até ativar uma das opções abaixo.**

Em qualquer opção, PostgreSQL, Redis, Qdrant e Ollama continuam sem portas expostas; só o frontend (que encaminha
`/api` para o backend) fica acessível. A documentação Swagger continua apenas local (`http://localhost:8000/docs`).

## Antes de publicar
1. Ative a 2FA na sua conta e defina `MFA_REQUIRED_ROLES=super_admin,account_manager,client_admin`.
2. No `.env`: `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `PUBLIC_BASE_URL=https://crm.seudominio.pt`.
3. Configure o email do sistema (`SMTP_*`) para a recuperação de palavra-passe.
4. Confirme a lista «Preparação para produção» em **Administração › Segurança** e uma cópia de segurança recente
   em **Monitorização do sistema**.
5. Atualize os endereços de retorno (redirect URIs) nas consolas da Google, Meta e Microsoft para o novo domínio
   (ver [ligacoes-plataformas.md](ligacoes-plataformas.md)).

## Opção A — Domínio próprio com Caddy (HTTPS automático)
Requisitos: um domínio (ex.: `crm.digitalxperience.pt`) com um registo DNS do tipo A a apontar para o IP público,
e as portas 80 e 443 encaminhadas no router para este computador.

```
DX_DOMAIN=crm.digitalxperience.pt
DX_ACME_EMAIL=email-para-avisos-do-certificado
```
```bash
docker compose --profile proxy up -d
```
O Caddy obtém e renova sozinho o certificado Let's Encrypt, envia HSTS e encaminha para o frontend.
Configuração: `infrastructure/caddy/Caddyfile`.

## Opção B — Cloudflare Tunnel (sem abrir portas)
Requisitos: domínio gerido na Cloudflare.
1. Cloudflare Zero Trust › Networks › Tunnels › Create a tunnel (tipo Cloudflared). Copie o token.
2. No túnel, adicione um *Public hostname*: `crm.seudominio.pt` → Service `http://frontend:80`.
3. No `.env`: `CLOUDFLARE_TUNNEL_TOKEN=…` (nunca no Git).
4. `docker compose --profile tunnel up -d`

O HTTPS é feito pela Cloudflare. Pode acrescentar Cloudflare Access para pedir autenticação extra antes do CRM.

## Depois de publicar
- Teste `https://crm.seudominio.pt` e o início de sessão com 2FA.
- Em Formulários, Tracking e Canais, os endereços passam a usar o domínio público.
- Para voltar a desligar: `docker compose stop caddy` (ou `cloudflared`).
