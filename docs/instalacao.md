# Manual de instalação — DX-CRM

O DX-CRM corre inteiramente em contentores Docker no seu computador ou servidor.
Nenhum serviço é publicado na Internet: as portas ficam ligadas apenas a `127.0.0.1`.

## Requisitos

| Componente | Notas |
|---|---|
| Windows 11 com WSL2, ou Linux (Ubuntu 22.04+) | macOS também funciona com Docker Desktop |
| Docker Desktop (Windows) ou Docker Engine + Compose v2 (Linux) | `docker compose version` deve responder |
| Git | para clonar e atualizar |
| 4 GB de RAM livres | 16 GB+ recomendados para a IA local |
| Ollama (opcional) | IA local (Fase 9); placa gráfica NVIDIA recomendada (ex.: RTX 5070 Ti) — ver [ia.md](ia.md) |

## Instalação no Windows 11

```powershell
cd C:\Projetos
git clone https://github.com/MIKEPER14/DX-CRM.git
cd DX-CRM
powershell -ExecutionPolicy Bypass -File scripts\install.ps1          # instalação limpa
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Demo    # com dados de demonstração
```

O instalador:

1. confirma que o Docker Desktop está instalado e a correr;
2. cria o ficheiro `.env` a partir de `.env.example`, com palavras-passe e chaves aleatórias;
3. pede o email do Super Administrador e mostra a palavra-passe gerada **uma única vez** — guarde-a num gestor de palavras-passe;
4. executa `docker compose up -d --build` e espera até o backend responder.

## Instalação em Linux

```bash
git clone https://github.com/MIKEPER14/DX-CRM.git && cd DX-CRM
./scripts/install.sh          # ou: ./scripts/install.sh --demo
```

## Instalação manual

```bash
cp .env.example .env
# edite .env: substitua todos os "altere-me" e preencha SUPERADMIN_PASSWORD
docker compose up -d --build
```

## Ligar Google, Meta e Microsoft (opcional)

As integrações de marketing e calendários precisam de credenciais da aplicação no `.env` (`GOOGLE_*`, `META_*`,
`MICROSOFT_*`). Passo a passo em [ligacoes-plataformas.md](ligacoes-plataformas.md). Sem elas, o CRM funciona
normalmente e essas integrações ficam "Pendente".

Os canais da caixa de entrada (WhatsApp, Messenger, Instagram) usam a mesma app Meta e precisam também de
`META_WEBHOOK_VERIFY_TOKEN`; o email só precisa dos dados SMTP/IMAP no próprio canal. Ver
[canais-comunicacao.md](canais-comunicacao.md).

## IA local (opcional)

Instale o Ollama no Windows, execute `ollama pull qwen3:14b` e `ollama pull bge-m3` e defina no `.env`
`OLLAMA_URL=http://host.docker.internal:11434`. Alternativa em Docker com GPU:
`docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ai up -d`. Sem Ollama o CRM funciona
normalmente e a IA aparece como indisponível. Ver [ia.md](ia.md).

## Endereços

| Serviço | Endereço |
|---|---|
| Aplicação | http://localhost:3000 |
| API | http://localhost:8000/api/v1 |
| Documentação da API (Swagger) | http://localhost:8000/docs |
| Estado | http://localhost:8000/api/v1/health |

## Ambiente de demonstração

Com `SEED_DEMO=true` (ou `-Demo` / `--demo` no instalador) são criadas 5 empresas fictícias com o prefixo
**DEMONSTRAÇÃO**, utilizadores `admin1..5@demo.dx-crm.example`, `comercial1..10@demo.dx-crm.example`
e `gestor@demo.dx-crm.example`, todos com a palavra-passe `DEMO_PASSWORD` do `.env`.
Todos os registos têm `is_demo = true` e podem ser removidos em **Configurações → Dados de demonstração**
(ou `docker compose exec backend python -m app.cli remove-demo`). Os dados reais nunca são tocados.

Na demonstração, a **Ginásio Vitalidade** tem o plano **Base** e a **Loja Verde Online** o plano **Pro**, para ver
o menu limitado aos módulos contratados (`admin4` e `admin5`). As restantes empresas demo não têm restrições.

As chaves das plataformas de newsletter (Brevo, Mailchimp, Klaviyo) e o token da Infinity Response **não vão para o
`.env`**: são de cada cliente e introduzem-se no próprio CRM (guardadas cifradas). Ver
[planos-newsletters-infinity.md](planos-newsletters-infinity.md).

## Atualizar

```bash
./scripts/update.sh            # Linux
scripts\update.ps1             # Windows
```

Faz cópia de segurança, `git pull`, reconstrói as imagens e aplica migrações automaticamente no arranque.

A partir da Fase 8 há também o serviço `worker` (automações, relatórios agendados e sincronizações em segundo
plano). Arranca com os restantes; para ver o que está a fazer: `docker compose logs -f worker`.

## Cópias de segurança

O serviço `backup` faz uma cópia automática todos os dias (base de dados e documentos) para a pasta `backups/` e
guarda 14 dias. Cópia imediata, reposição e recomendações em [backups.md](backups.md).

```bash
./scripts/backup.sh                                        # cópia manual imediata
./scripts/restore.sh backups/<ficheiro>.dump [backups/<documentos>.tar.gz]   # pede confirmação
```

A pasta `backups/` está no `.gitignore`. Copie os ficheiros para um local seguro fora do computador.

## Acesso a partir da Internet (opcional, só quando decidir)

Por omissão nada é exposto. Para publicar com HTTPS há duas opções prontas, que só arrancam quando pedidas:
Caddy com domínio próprio (`docker compose --profile proxy up -d`) ou Cloudflare Tunnel
(`docker compose --profile tunnel up -d`). Antes, siga a lista de [publicacao.md](publicacao.md) (2FA obrigatória,
`COOKIE_SECURE=true`, `PUBLIC_BASE_URL` em HTTPS). Nunca exponha PostgreSQL, Redis, Qdrant ou Ollama.

## Problemas comuns

| Sintoma | Solução |
|---|---|
| `variable is not set` ao arrancar | falta uma variável obrigatória no `.env` |
| Backend reinicia em ciclo | `docker compose logs backend` — normalmente palavra-passe da BD alterada depois do primeiro arranque |
| Porta 3000/8000 ocupada | pare o outro serviço ou altere o mapeamento em `docker-compose.yml` |
| Esqueci a palavra-passe do Super Admin | outro Super Admin pode redefini-la em **Administração → Utilizadores**; a recuperação por linha de comandos fica para uma fase seguinte |
