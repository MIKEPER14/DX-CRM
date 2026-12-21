# Manual de integrações e webhooks — DX-CRM

## Webhooks de entrada (disponível)

Cada webhook tem um endereço próprio e um token secreto:

```
POST {PUBLIC_BASE_URL}/api/v1/hooks/{id_publico}
Cabeçalho: X-DX-Webhook-Token: <token>      (ou ?token=<token> no URL, para ferramentas sem cabeçalhos)
Content-Type: application/json  ou  application/x-www-form-urlencoded
```

O token só é visível para administradores na ficha do webhook e pode ser substituído com **Rodar segredo**; é guardado cifrado na base de dados. Limite: 120 pedidos por minuto por webhook
(`WEBHOOK_RATE_LIMIT_PER_MINUTE`).

### Campos reconhecidos

O CRM aceita os nomes mais comuns em português e inglês (WordPress, Elementor, Contact Form 7, Gravity Forms,
Meta Lead Ads `field_data`). Exemplos:

| Campo CRM | Aceita também |
|---|---|
| first_name / last_name / full_name | nome, apelido, your-name, name |
| email | e-mail, your-email |
| phone | telefone, telemovel, whatsapp, your-phone (números de 9 dígitos portugueses recebem +351) |
| company_name | empresa, company |
| message, service, budget, location, nif, sector | mensagem, servico, orcamento, cidade, vat, setor |
| consent | consentimento, rgpd, acceptance |
| Atribuição | utm_source, utm_medium, utm_campaign, utm_content, utm_term, gclid, gbraid, wbraid, fbclid, landing_page, referrer, campaign_id, ad_id, adset_id, form_id |

Campos com nomes diferentes podem ser mapeados no webhook (`field_mapping`, ex.: `{"email": "dados.correio"}`).
É obrigatório pelo menos email ou telefone.

### Regras de processamento

- **Idempotência**: o mesmo evento (cabeçalho `Idempotency-Key`, `event_id` ou impressão digital do payload)
  só é processado uma vez; repetições devolvem `"status": "duplicate"`.
- **Contacto**: deduplicado por email e depois por telefone.
- **Empresa**: se vier `company_name`, o contacto é ligado à empresa com esse nome (sem distinguir maiúsculas) ou é criada uma nova.
- **Lead**: cada entrada válida cria uma lead com a sua atribuição.
- **Oportunidade**: só é criada se o contacto não tiver já uma oportunidade aberta nesse funil.
- **Origem**: inferida de gclid/fbclid/UTM (google_ads, meta_ads, linkedin, email, orgânico, direto…).

### Exemplo com cURL

```bash
curl -X POST "http://localhost:3000/api/v1/hooks/<id_publico>" \
  -H "Content-Type: application/json" \
  -H "X-DX-Webhook-Token: <token>" \
  -d '{"nome":"Ana Exemplo","email":"ana@exemplo.pt","telefone":"912345678",
       "mensagem":"Pedido de orçamento","utm_source":"google","utm_medium":"cpc","gclid":"teste"}'
```

Resposta: `{"status":"processed","contact_id":"…","lead_id":"…","opportunity_id":"…",
"contact_created":true,"opportunity_created":true}`.

### WordPress — Contact Form 7

Use um plugin de webhooks para CF7 (ex.: "CF7 to Webhook") e indique o URL com `?token=<token>`.
Os campos `your-name`, `your-email`, `your-phone`, `your-message` são reconhecidos automaticamente.

### Elementor Pro

Em **Ações após envio → Webhook**, cole o URL com `?token=<token>`. Ative "Advanced Data" se quiser
enviar também os metadados; os campos em `fields.*` são lidos automaticamente.

### n8n / Zapier / Make

Nó **HTTP Request**: método POST, URL do webhook, cabeçalho `X-DX-Webhook-Token`, corpo JSON com os campos acima.
Envie `Idempotency-Key` com o ID do evento de origem para evitar duplicados em repetições.

## Agente Rafael — API (recomendado)

O Rafael continua um projeto independente: liga-se apenas pela API, **nunca à base de dados**. Um administrador
cria uma chave em **Rafael IA → Chaves de API** (escolhendo a empresa no topo). O token `dxa_…` só é mostrado uma
vez; guarde-o numa variável de ambiente do Rafael. Pode ser rodado ou desativado a qualquer momento.

- Base: `<endereço do DX-CRM>/api/v1/agent` · cabeçalho `Authorization: Bearer dxa_…` · JSON.
- Todas as ações ficam em **Registo de ações** (ok, recusada, erro). Limite de pedidos por chave.

| Método e caminho | Permissão | Corpo / notas |
|---|---|---|
| `GET /me` | — | chave, empresa e permissões |
| `GET /pipelines` | — | funis e fases (`kind`: open/won/lost) |
| `GET /contacts/lookup?email=…` ou `?phone=…` | `contacts:read` | devolve `agent_paused` |
| `GET /conversations/{conversation_id}` | — | `{known, paused, contact_id}` |
| `POST /leads` | `leads:create` | mesmo formato do webhook (ver tabela abaixo); `lead_score` só com `score:update` |
| `PATCH /contacts/{id}` | `contacts:update` | first_name, last_name, email, phone, whatsapp, company_name, website, location… |
| `POST /opportunities/{id}/qualify` | `opportunities:qualify` | `{qualification: {...}, lead_score?}` |
| `POST /opportunities/{id}/score` | `score:update` | `{lead_score: 0-100, reason?}` — combinada com as regras do Lead Scoring (peso configurável) |
| `POST /opportunities/{id}/notes` | `notes:create` | `{text}` |
| `POST /opportunities/{id}/move` | `opportunities:move` | `{stage_id` ou `stage_name, reason?}` — só fases abertas |
| `POST /meeting-requests` | `meetings:request` | `{opportunity_id, preferred_times[], notes?}` — cria tarefa de alta prioridade para o comercial confirmar; não marca a reunião |
| `POST /tasks` | `tasks:create` | `{title, description?, type?, priority?, due_at?, opportunity_id` ou `contact_id}` |
| `POST /opportunities/{id}/assign` | `contacts:assign` | `{owner_id?, reason?}` — sem `owner_id` usa a rotação da chave |
| `GET /inbox/conversations` | `inbox:reply` | conversas transferidas para o agente (por omissão só as que têm mensagens por ler) |
| `GET /inbox/conversations/{id}/messages` | `inbox:reply` | últimas 50 mensagens e se ainda pode responder (`can_reply`) |
| `POST /inbox/conversations/{id}/messages` | `inbox:reply` | `{body}` — mesmas regras que as respostas humanas (24 h, exclusões, modo de teste) |
| `POST /inbox/conversations/{id}/handoff` | `inbox:reply` | `{reason?}` — devolve a conversa a um comercial |
| `GET /knowledge/search?q=…&limit=5` | `knowledge:read` | excertos da Base de Conhecimento da empresa (módulo IA) com título e relevância |

**Conversa assumida por um comercial**: as respostas incluem `agent_paused: true`. O Rafael deve deixar de
responder automaticamente a esse contacto; `move` e `assign` são recusados com `409` até o comercial carregar em
**Retomar agente**. Consulte `GET /conversations/{id}` antes de responder.

## Agente Rafael (via webhook do tipo "rafael")

O Rafael é um projeto independente e **não acede à base de dados**. Cria-se um webhook com tipo `rafael`;
o Rafael envia, além dos dados de contacto:

| Campo | Significado |
|---|---|
| business_area, need, company_size | área de negócio, necessidade, dimensão |
| runs_ads, budget_eur, urgency, decision_maker | qualificação |
| meeting | pedido/marcação de reunião (texto ou objeto, guardado tal como enviado) |
| lead_score | 0–100 |
| commercial_summary, recommended_services, next_action | resumo comercial |
| conversation_id, conversation_history | referência da conversa |

Estes campos aparecem no separador **IA** da ficha do contacto e em **Rafael IA**. Uma segunda conversa do
mesmo contacto atualiza a qualificação sem duplicar a oportunidade.

## Tracking do site

Script: `<script async src="<PUBLIC_BASE_URL>/api/v1/public/track.js" data-site="dxs_…"></script>` (copiado em
**Tracking e UTMs**), no `<head>` ou numa tag HTML personalizada do GTM.

- Guarda no navegador (90 dias) o identificador do visitante e a primeira/última origem: utm_source, utm_medium,
  utm_campaign, utm_content, utm_term, gclid, gbraid, wbraid, fbclid, campaign_id, ad_id, adset_id, página de
  entrada e referência.
- **Consentimento**: com "Exigir consentimento", nada é enviado sem `analytics`; os click IDs só com `ads`. Lê o
  Consent Mode do Google no `dataLayer` (`analytics_storage`, `ad_storage`) ou recebe
  `dxTrack('consent', {analytics: true, ads: true})` do banner de cookies.
- Acrescenta campos ocultos (`dx_visitor_id`, `utm_*`, `gclid`…) aos formulários da página; os webhooks e os
  formulários do DX-CRM usam-nos para ligar as visitas à lead.
- O servidor só aceita visitas dos domínios autorizados e limita pedidos por IP.

## Formulários do DX-CRM

Código de incorporação (em **Formulários → Código e pré-visualização**):
`<script async src="<PUBLIC_BASE_URL>/api/v1/public/forms/dxf_…/embed.js"></script>` — cria um iframe, passa
UTMs/click IDs/visitante e ajusta a altura. Alternativas: iframe simples ou link direto. Proteções: domínios
autorizados (`frame-ancestors`), campo isco anti-spam, limite de envios por IP e deduplicação de reenvios.

> Enquanto `PUBLIC_BASE_URL` apontar para `localhost`, o tracking e os formulários só funcionam no próprio
> computador. Para publicar na Internet com HTTPS (Caddy ou Cloudflare Tunnel), siga [publicacao.md](publicacao.md).

## Conversões offline (Google Ads e Meta CAPI)

Configuração em **Conversões offline**. Eventos: **qualificada** (fase marcada como marco de qualificação) e
**ganha**. Regras: consentimento de marketing obrigatório; Google exige gclid/gbraid/wbraid; Meta usa email e
telefone em SHA-256 e `fbc` a partir do fbclid; cada evento de cada oportunidade é preparado uma única vez
(`{oportunidade}:{evento}`). Em modo de teste o evento fica com o estado "Teste" e o conteúdo que seria enviado.

Modo de produção (Fase 5): só pode ser ativado quando não falta nada (developer token, conta Google Ads ligada em
Integrações, ação de conversão; pixel e token da Conversions API para a Meta). Os eventos novos ficam "Na fila" e
são enviados a cada `CONVERSIONS_SEND_INTERVAL_MINUTES` ou com **Enviar agora**: Google Ads
`customers/{id}:uploadClickConversions` (partial failure, `orderId` = chave de deduplicação, consentimento
`adUserData`), Meta `/{pixel}/events` (com `test_event_code` se preenchido). Até 5 tentativas; depois "Erro".
Eventos de teste e de demonstração nunca são enviados.

## Calendários

- **Exportação .ics** (disponível): cada reunião pode ser descarregada e importada no Google Calendar, Outlook
  ou Apple Calendar.
- **Google Calendar** e **Outlook** (Fase 5): cada utilizador liga o seu calendário em Configurações. As reuniões
  de que é responsável são copiadas (CRM → calendário) sem convidados, por isso nunca são enviados convites.
  Alterações atualizam o evento; reuniões canceladas, eliminadas ou passadas a outro responsável saem do calendário.

## Ligações diretas às plataformas de marketing (Fase 5)

Configuração da aplicação: [ligacoes-plataformas.md](ligacoes-plataformas.md). Por empresa, em **Integrações**:

| Ligação | Recursos descobertos | O que é sincronizado (só leitura) |
|---|---|---|
| Google | Propriedades GA4 | Sessões, utilizadores, novos utilizadores, sessões envolvidas, eventos-chave e receita por dia e canal (GA4 Data API) |
| Google | Contas Google Ads (diretas e geridas pela MCC de `GOOGLE_ADS_LOGIN_CUSTOMER_ID`) | Investimento, impressões, cliques, conversões e valor por campanha e dia (GAQL `searchStream`) |
| Google | Sites do Search Console | Cliques, impressões e posição por dia e por pesquisa (até 5000 linhas) |
| Google | Fichas do Business Profile | Visualizações (Maps/Pesquisa), chamadas, cliques no website, direções, conversas; avaliações |
| Meta | Contas de anúncios | Investimento, impressões, cliques, conversões (ações agregadas `lead` e `purchase`) por campanha e dia |
| Meta | Páginas do Facebook e contas de Instagram | Número de seguidores (um registo por dia) |

Os recursos descobertos ficam desativados até o administrador marcar os que pertencem à empresa. Desligar uma
conta retira a autorização na plataforma e apaga os dados sincronizados dessa ligação (as métricas de campanhas
ficam no histórico). Os dados das plataformas são reais (`is_demo = false`); o custo por lead usa as leads do CRM.

## Caixa de entrada omnicanal (Fase 6)

Configuração em **Comunicações › Canais** (guia: [canais-comunicacao.md](canais-comunicacao.md)).

| Canal | Receção | Envio (só em modo de produção) |
|---|---|---|
| WhatsApp Business Cloud API | Webhook da Meta (`messages`, estados de entrega), imagens e documentos descarregados para Documentos | `POST /{phone-number-id}/messages`: texto nas 24 h, modelos aprovados depois, imagens/documentos |
| Facebook Messenger | Webhook da Meta (`object=page`), ecos ignorados | `POST /{page-id}/messages` (`RESPONSE`; `HUMAN_AGENT` entre 24 h e 7 dias, só pessoas); anexos por `POST /{page-id}/message_attachments` + `attachment_id` |
| Instagram Direct | Webhook da Meta (`object=instagram`) | `POST /{page-id}/messages` com o IGSID; anexos por `message_attachments` + `MEDIA_SHARE` |
| Email | IMAP só leitura (`BODY.PEEK`), a cada `EMAIL_POLL_INTERVAL_MINUTES` | SMTP, como resposta ao último email |
| Chat do website | Widget `/api/v1/public/chat.js` (domínios autorizados, rate limiting) | Resposta aparece no widget |

O webhook `POST /api/v1/public/meta/webhook` exige a assinatura `X-Hub-Signature-256` (HMAC-SHA256 com
`META_APP_SECRET`). A verificação (`GET`) usa `META_WEBHOOK_VERIFY_TOKEN`. Todos os canais começam em modo de teste;
canais e conversas de demonstração nunca enviam.

## Newsletters e Infinity Response (Fase 7)

Guia completo: [planos-newsletters-infinity.md](planos-newsletters-infinity.md).

| Integração | Autenticação | Endpoints oficiais usados |
|---|---|---|
| Brevo | Cabeçalho `api-key` | `GET /v3/account`, `GET /v3/contacts/lists`, `GET /v3/emailCampaigns?status=sent&statistics=globalStats`, `POST /v3/contacts` |
| Mailchimp | HTTP Basic (chave) | `GET /3.0/ping`, `GET /3.0/lists`, `GET /3.0/reports`, `PUT /3.0/lists/{id}/members/{md5(email)}` |
| Klaviyo | `Authorization: Klaviyo-API-Key`, `revision: 2026-10-15` | `GET /api/lists`, `GET /api/campaigns`, `POST /api/campaign-values-reports`, `POST /api/profile-subscription-bulk-create-jobs` |
| Infinity Response (HighLevel) | `Bearer` token de integração privada, `Version: v3` | `POST /contacts/search`, `POST /contacts/upsert` |

Webhook de entrada da Infinity Response: `POST /api/v1/public/infinity/<chave>` com `X-DX-Webhook-Token`.

## Webhooks de saída dos workflows (Fase 8)

A ação «Webhook» de um workflow envia um POST JSON para um endereço `https` público (endereços internos ou privados
são recusados), só em modo de produção e nunca com dados de demonstração. Cabeçalhos: `X-DX-Event` (gatilho),
`X-DX-Delivery` (id da execução) e `X-DX-Signature: sha256=<HMAC-SHA256 do corpo>` com o segredo do workflow
(botão «Ver segredo de assinatura» no editor, só administradores). Ver [automacoes.md](automacoes.md).

## Integrações pendentes

Google Ads, Meta Ads, GA4, Search Console, Google Business Profile, Google Calendar e Outlook mostram
**Pendente** enquanto faltarem as credenciais da aplicação no `.env`, **Disponível** quando estão configuradas e
**Ligada** quando a empresa tem um recurso ativo. Os canais da Fase 6 mostram **Pendente** enquanto faltar
`META_APP_SECRET`/`META_WEBHOOK_VERIFY_TOKEN` (WhatsApp, Messenger, Instagram) e **Ligada** quando a empresa tem um
canal ativo. Brevo, Mailchimp, Klaviyo e Infinity Response mostram **Disponível** e passam a **Ligada** quando a
empresa tem uma ligação testada com sucesso. Nenhuma envia mensagens nem altera campanhas.
