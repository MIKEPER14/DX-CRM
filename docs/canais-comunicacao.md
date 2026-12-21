# Canais de comunicação e caixa de entrada (Fase 6)

A caixa de entrada junta numa só lista as conversas de **WhatsApp Business (Cloud API)**, **Facebook Messenger**,
**Instagram Direct**, **email** e do **chat do website**. Cada canal é configurado por empresa em **Comunicações ›
Canais** (administradores).

## Regras de segurança

- Todos os canais começam em **modo de teste**: as respostas ficam registadas no CRM (estado «Modo de teste») e
  **nada é enviado** aos contactos. Os canais e conversas de demonstração nunca enviam.
- O **modo de produção** só fica disponível quando o canal tem todos os dados, e exige um teste de ligação (só leitura)
  e a confirmação explícita do administrador. Pode voltar a «teste» a qualquer momento.
- Tokens e palavras-passe ficam cifrados na base de dados e nunca são mostrados de novo.
- Regras das plataformas aplicadas pelo CRM (para pessoas e agentes):
  - **WhatsApp:** texto livre só até 24 h depois da última mensagem do contacto. Depois disso, só modelos aprovados
    pela Meta. Os modelos de marketing exigem consentimento de marketing. Uma resposta «STOP», «PARAR», «SAIR» ou
    «CANCELAR» marca o contacto como excluído, e o CRM deixa de enviar.
  - **Messenger/Instagram:** resposta normal até 24 h. Entre 24 h e 7 dias, só respostas humanas (etiqueta
    `HUMAN_AGENT`). Depois de 7 dias não é possível responder, e só se responde a quem escreveu primeiro. O envio de
    anexos a partir do CRM ainda não está disponível nestes canais.
  - **Email:** a caixa é lida por IMAP em modo só de leitura (as mensagens não são marcadas como lidas). Na primeira
    leitura só fica registado o ponto de partida, sem importar o histórico.
- Mensagens de pessoas desconhecidas criam contacto, lead e oportunidade (opção «Criar contacto, lead e
  oportunidade», ativa por omissão exceto no email). No chat do site, isto só acontece quando o visitante deixa email
  ou telefone.

## Webhook da Meta (WhatsApp, Messenger e Instagram)

1. No `.env`, defina `META_APP_SECRET` (painel da app › Definições › Básicas › Chave secreta da app). Defina também
   `META_WEBHOOK_VERIFY_TOKEN`, um texto aleatório inventado por si.
2. Em **Canais**, copie o «URL de retorno»: `PUBLIC_BASE_URL/api/v1/public/meta/webhook`.
3. No painel da app Meta, em **Webhooks**, configure esse URL e o mesmo token de verificação. Subscreva:
   - WhatsApp Business Account: `messages`
   - Page: `messages` (Messenger)
   - Instagram: `messages`
4. O CRM verifica a assinatura `X-Hub-Signature-256` de cada pedido e rejeita os que não forem válidos.

> A Meta só consegue entregar mensagens a um endereço público com HTTPS. Publique o CRM seguindo [publicacao.md](publicacao.md).
> Até lá, use os canais em modo de teste e as conversas de demonstração.

## WhatsApp Business (Cloud API)

1. Em business.facebook.com › WhatsApp Manager, registe o número. Anote o **Phone number ID** e o **ID da conta
   WhatsApp Business (WABA)**.
2. Em Definições da empresa › Utilizadores do sistema, crie um utilizador de sistema com acesso à app e à conta
   WhatsApp. Gere um **token permanente** com `whatsapp_business_messaging` e `whatsapp_business_management`.
3. No CRM, crie um canal WhatsApp com esses dados e carregue em **Testar ligação**.
4. Use **Modelos** para sincronizar os modelos aprovados. São necessários para escrever fora das 24 h e para iniciar
   conversas a partir da ficha do contacto.

## Facebook Messenger e Instagram Direct

1. A Página tem de estar ligada à app Meta. Para o Instagram, a conta profissional tem de estar ligada à Página.
2. Gere um **token de acesso da Página** com `pages_messaging`, `pages_manage_metadata` e, para o Instagram,
   `instagram_basic` e `instagram_manage_messages`.
3. Crie o canal com o ID da Página (e o ID da conta de Instagram) e o token.
4. Para mensagens de pessoas fora da equipa da app, a Meta exige a revisão da app (App Review) com estas permissões.

## Email (SMTP/IMAP)

Indique o endereço, os servidores SMTP (porta 587 STARTTLS ou 465 SSL) e IMAP (993 SSL), os utilizadores e as
palavras-passe. Com Gmail ou Microsoft 365, use uma palavra-passe de aplicação. A caixa é lida a cada
`EMAIL_POLL_INTERVAL_MINUTES` (2 por omissão), ou em **Ler agora**. As respostas seguem como resposta ao último email
recebido («Re: assunto», `In-Reply-To`).

## Chat do website

Crie um canal «Chat do website», indique os domínios autorizados e copie o código para o site (antes de `</body>`).
O widget não usa cookies: guarda apenas um identificador aleatório da conversa no navegador do visitante. As respostas
da equipa aparecem no widget em poucos segundos. Enquanto o CRM só corre no seu computador, o chat só funciona
localmente até o CRM ser publicado ([publicacao.md](publicacao.md)).

## Agentes virtuais (API do Rafael)

Na caixa de entrada, **Transferir para agente** entrega a conversa ao agente. Com a permissão `inbox:reply` na chave,
o agente usa:

- `GET /api/v1/agent/inbox/conversations`: conversas transferidas com mensagens por ler
- `GET /api/v1/agent/inbox/conversations/{id}/messages`
- `POST /api/v1/agent/inbox/conversations/{id}/messages` com `{"body": "…"}`, que segue as mesmas regras (24 h,
  exclusões, modo de teste); o agente nunca usa `HUMAN_AGENT`
- `POST /api/v1/agent/inbox/conversations/{id}/handoff` devolve a conversa a um comercial

Quando um comercial carrega em **Assumir conversa**, o agente fica em pausa e as chamadas respondem 409. Todas as
ações ficam registadas.
