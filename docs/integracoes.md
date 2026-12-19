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

## Calendários

- **Exportação .ics** (disponível): cada reunião pode ser descarregada e importada no Google Calendar, Outlook
  ou Apple Calendar.
- **Google Calendar** e **Outlook** (pendentes): conectores criados em Integrações; a sincronização exige
  credenciais OAuth e fica para a Fase 4.

## Integrações pendentes

Google Ads, Meta Ads, GA4, Search Console, Google Business Profile, WhatsApp, Email, Brevo/Mailchimp, Infinity
e outras estão listadas em **Integrações** com o estado **Pendente**. Serão ativadas nas fases indicadas no
[PLAN.md](../PLAN.md), quando houver credenciais configuradas. Nenhuma envia mensagens nem altera campanhas
nesta fase.
