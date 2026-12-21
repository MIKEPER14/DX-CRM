# Guia: ligar o DX-CRM diretamente à Google, à Meta e à Microsoft

O DX-CRM liga-se às **APIs oficiais**, sem intermediários (o Windsor.ai deixou de ser necessário). Há dois níveis:

1. **Credenciais da aplicação DX-CRM**: criadas **uma única vez** pela Digital Xperience (este guia) e colocadas no
   ficheiro `.env`. Nunca vão para o Git.
2. **Autorização de cada cliente**: em **Integrações**, com a empresa escolhida, um administrador clica em
   «Ligar conta Google» / «Ligar conta Meta» e autoriza com a conta que tem acesso aos dados do cliente
   (normalmente a conta da agência, que já gere o GA4, a MCC do Google Ads e o Business Manager). Os tokens ficam
   cifrados na base de dados e nunca são mostrados.

Enquanto as variáveis do passo 1 estiverem vazias, as integrações aparecem como **«Pendente · requer credenciais»**
e nenhum botão de ligação é mostrado.

> O DX-CRM só **lê** dados de marketing. Não altera campanhas, orçamentos, páginas, fichas nem responde a avaliações.
> As únicas escritas são: conversões offline/Conversions API (só em **modo de produção**, ativado por si em
> Conversões) e eventos nos calendários dos comerciais (sem convidados, sem emails).

Depois de alterar o `.env`, reinicie: `docker compose up -d --build` (ou só `docker compose up -d backend`).

## URIs de redirecionamento

Com `PUBLIC_BASE_URL=http://localhost:3000` (o valor por omissão), registe exatamente:

| Plataforma | URI |
|---|---|
| Google | `http://localhost:3000/api/v1/integrations/oauth/google/callback` |
| Meta | `http://localhost:3000/api/v1/integrations/oauth/meta/callback` |
| Microsoft | `http://localhost:3000/api/v1/integrations/oauth/microsoft/callback` |

A página **Integrações** mostra estes endereços com um botão para copiar. Quando o CRM for publicado com HTTPS
([publicacao.md](publicacao.md)), acrescente os novos endereços (`https://crm.seudominio.pt/api/v1/...`) e atualize `PUBLIC_BASE_URL`.

---

## 1. Google (GA4, Google Ads, Search Console, Business Profile, Google Calendar)

### 1.1 Projeto no Google Cloud

1. Abra <https://console.cloud.google.com/> com a conta Google da agência e crie um projeto (ex.: `DX-CRM`).
2. Em **APIs e serviços → Biblioteca**, ative:
   - Google Analytics Admin API
   - Google Analytics Data API
   - Google Ads API
   - Google Search Console API
   - My Business Account Management API
   - My Business Business Information API
   - Business Profile Performance API
   - Business Profile Reviews API (avaliações)
   - Google Calendar API (só se os comerciais forem ligar o Google Calendar)

### 1.2 Ecrã de consentimento (Google Auth Platform)

1. **Branding**: nome «DX-CRM», email de suporte, logótipo opcional.
2. **Público-alvo**: tipo **Externo**. Enquanto estiver em «Testes», acrescente em **Utilizadores de teste** as
   contas Google que vão autorizar (a da agência e as dos comerciais).
   - Atenção: em modo de testes a Google faz **expirar a autorização ao fim de 7 dias**. Para uso contínuo, passe a
     aplicação para **Em produção**. Sem verificação, a Google mostra um aviso «aplicação não verificada» (basta
     continuar) e limita a 100 utilizadores; para retirar o aviso, peça a verificação (os scopes do Google Ads,
     Analytics, Search Console e Calendar são «sensíveis»).
3. **Acesso a dados**: não é obrigatório acrescentar scopes aqui; o CRM pede-os no momento da ligação:
   `analytics.readonly`, `adwords`, `webmasters.readonly`, `business.manage` (marketing) e `calendar.events`
   (calendário).

### 1.3 Cliente OAuth

1. **Clientes → Criar cliente → Aplicação Web**, nome «DX-CRM».
2. Em **URIs de redirecionamento autorizados**, cole o URI Google da tabela acima.
3. Copie o ID e o segredo para o `.env`:

```
GOOGLE_CLIENT_ID=....apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
```

### 1.4 Google Ads: developer token e MCC

1. Na conta **MCC** (gestor) da agência: **Admin → Centro de API** (API Center). Preencha os dados e aceite os termos;
   recebe um *developer token*.
2. Nível de acesso:
   - **Teste**: só funciona com contas de teste. Serve para validar a ligação.
   - **Explorer**: acesso imediato a contas reais com limites diários reduzidos; suficiente para relatórios de
     poucas contas.
   - **Básico**: pedido no Centro de API (descrever o uso: «CRM interno da agência, leitura de métricas de
     campanhas dos clientes geridos pela nossa MCC e envio de conversões offline»). A aprovação demora alguns dias.
3. No `.env`:

```
GOOGLE_ADS_DEVELOPER_TOKEN=...
GOOGLE_ADS_LOGIN_CUSTOMER_ID=123-456-7890   # ID da MCC
```

Com a MCC configurada, ao ligar a conta Google o CRM lista todas as contas geridas (exceto subgestores e contas
canceladas); escolha a do cliente. Sem developer token, GA4, Search Console e Business Profile já funcionam e o
Google Ads aparece com o aviso correspondente.

### 1.5 Business Profile: pedido de acesso

As APIs do Business Profile têm quota **0** até a Google aprovar o projeto. Preencha o formulário de pedido de
acesso indicado em <https://developers.google.com/my-business/content/prereqs> com o número do projeto do passo 1.1
e uma conta que gere fichas verificadas há mais de 60 dias. Até à aprovação, a sincronização das fichas mostra
um erro de quota em Integrações (os restantes serviços não são afetados).

### 1.6 Search Console e GA4

Não precisam de pedidos extra: a conta que autoriza tem de ter acesso à propriedade GA4 (Leitor ou superior) e ao
site no Search Console (Proprietário ou Utilizador completo/restrito). Sites «não verificados» são ignorados.

---

## 2. Meta (Facebook Ads, Instagram Ads, páginas e Instagram)

### 2.1 Aplicação

1. Em <https://developers.facebook.com/apps>, **Criar aplicação**, associada ao **portfólio empresarial
   (Business Manager) da agência**, com o caso de utilização de anúncios/Marketing API (tipo «Empresa»).
2. Em **Definições da aplicação → Básicas**: copie o ID e a chave secreta; preencha a política de privacidade.
3. Adicione o produto **Iniciar sessão com o Facebook** e, em **Definições**, acrescente o URI Meta da tabela acima
   em «URIs de redirecionamento OAuth válidos» (`localhost` é aceite em desenvolvimento).
4. No `.env`:

```
META_APP_ID=...
META_APP_SECRET=...
```

### 2.2 Permissões

O CRM pede: `ads_read`, `business_management`, `pages_show_list`, `pages_read_engagement`, `instagram_basic`.

- Em **modo de desenvolvimento**, a aplicação funciona para as pessoas com função na aplicação (administrador,
  programador ou testador). Se os clientes deram acesso às contas de anúncios e páginas ao **Business Manager da
  agência**, basta autorizar com a conta da agência: é o cenário recomendado.
- Para clientes autorizarem com as suas próprias contas, é preciso **Acesso avançado** (App Review) a estas
  permissões e verificação da empresa.

O token da Meta dura cerca de 60 dias e não pode ser renovado automaticamente. Quando expira, a ligação aparece como
«Requer nova autorização» com o botão **Voltar a ligar**.

### 2.3 Conversions API (envio de conversões)

É configurada por cliente em **Conversões**:

1. No **Gestor de Eventos** do cliente, escolha o conjunto de dados (pixel) → **Definições → Conversions API →
   Gerar token de acesso**.
2. Cole o token e o ID do pixel na página Conversões do DX-CRM (o token fica cifrado e nunca é mostrado).
3. Recomendado: preencha o **Código de evento de teste** (separador «Testar eventos») para validar sem afetar as
   campanhas; apague-o quando estiver tudo certo.

---

## 3. Google Ads: conversões offline

1. No Google Ads do cliente: **Objetivos → Conversões → Nova ação de conversão → Importar → Cliques (CRM / ficheiros)**.
   Crie, por exemplo, «CRM - Lead qualificada» e «CRM - Venda».
2. Em **Conversões** no DX-CRM escolha a conta Google Ads (já ligada em Integrações) e as ações na lista.
3. Mude o modo para **Produção** e confirme. Os eventos novos ficam «Na fila» e são enviados a cada 10 minutos
   (ou com **Enviar agora**). Só são enviados eventos com gclid/gbraid/wbraid e consentimento de marketing.
   Os eventos criados em modo de teste e os dados de demonstração nunca são enviados.

---

## 4. Microsoft (Outlook / Microsoft 365)

1. Em <https://entra.microsoft.com/> → **Aplicações → Registos de aplicações → Novo registo**:
   - Nome «DX-CRM»; tipos de conta: **Contas em qualquer diretório organizacional e contas Microsoft pessoais**
     (ou só a sua organização, e nesse caso use o ID do inquilino em `MICROSOFT_TENANT`).
   - URI de redirecionamento: plataforma **Web**, URI Microsoft da tabela acima.
2. **Certificados e segredos → Novo segredo do cliente**: copie o **valor** (só aparece uma vez).
3. **Permissões de API → Microsoft Graph → Permissões delegadas**: `openid`, `email`, `offline_access`, `User.Read`,
   `Calendars.ReadWrite`.
4. No `.env`:

```
MICROSOFT_CLIENT_ID=...        # ID da aplicação (cliente)
MICROSOFT_CLIENT_SECRET=...
MICROSOFT_TENANT=common
```

Cada comercial liga o seu calendário em **Configurações → O meu calendário**.

---

## 5. Sincronização automática

| Variável | Por omissão | O que faz |
|---|---|---|
| `SYNC_INTERVAL_MINUTES` | 360 | Intervalo entre sincronizações de cada recurso ativo |
| `SYNC_DAYS` | 30 | Dias recolhidos em cada sincronização automática (corrige dados revistos pelas plataformas) |
| `CALENDAR_SYNC_INTERVAL_MINUTES` | 5 | Envio de reuniões novas/alteradas para os calendários |
| `CONVERSIONS_SEND_INTERVAL_MINUTES` | 10 | Envio das conversões em fila (só empresas em modo de produção) |
| `GOOGLE_ADS_API_VERSION` | v26 | Versão da Google Ads API |
| `META_GRAPH_VERSION` | v27.0 | Versão da Graph/Marketing API |

Para o histórico inicial, use **Sincronizar agora** com 90 ou 365 dias. O registo de sincronizações (com erros
legíveis) está no fundo da página Integrações.

## 6. Problemas frequentes

- **«Credenciais da aplicação em falta no .env»**: faltam variáveis do passo 1; reinicie o backend depois de as pôr.
- **redirect_uri_mismatch**: o URI registado não coincide letra a letra com o da página Integrações.
- **Google: a ligação deixa de funcionar ao fim de 7 dias**: o ecrã de consentimento está em «Testes» (ver 1.2).
- **Google Ads: «DEVELOPER_TOKEN_NOT_APPROVED»**: o token só tem acesso de teste (ver 1.4).
- **Business Profile: erro de quota**: falta a aprovação do pedido de acesso (ver 1.5).
- **Meta: contas de anúncios em falta**: a conta que autorizou não tem acesso a elas no Business Manager.
