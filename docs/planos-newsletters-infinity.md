# Planos por cliente, newsletters e Infinity Response (Fase 7)

## 1. Planos comerciais e módulos por cliente

O **Super Administrador** define, em **Administração › Clientes › Plano e módulos**, o que cada empresa contratou:

| Plano | Módulos |
|---|---|
| Base | Núcleo CRM, Tarefas e calendário, Captação de leads |
| Pro | Base + Propostas e vendas, Caixa de entrada omnicanal, Marketing digital, Newsletters, Relatórios e BI |
| Premium | Todos os módulos |
| Personalizado | Núcleo CRM + os módulos que escolher |
| Sem restrições | Todos os módulos (estado das empresas criadas antes da Fase 7) |

Módulos: Núcleo CRM (sempre incluído: dashboard, leads, contactos, empresas, funil, oportunidades, documentos,
importação/exportação), Tarefas e calendário, Propostas e vendas, Captação de leads (formulários, tracking,
webhooks), Caixa de entrada omnicanal, Marketing digital, Conversões offline, Newsletters, Relatórios e BI,
Agentes de IA (Rafael) e Integração Infinity Response.

O que acontece quando um módulo não está contratado:
- o menu do cliente não o mostra, e os separadores correspondentes desaparecem da ficha do contacto;
- abrir o endereço diretamente mostra «Módulo não incluído no plano»;
- o **servidor recusa** o acesso (HTTP 403 `module_not_contracted`), incluindo a API do Rafael, os webhooks de
  leads, os formulários, o tracking, as mensagens da Meta e as tarefas automáticas (sincronizações, leitura de email,
  envio de conversões);
- **nenhum dado é apagado**: ao reativar o módulo, tudo volta a aparecer.

A equipa DX em vista global (sem empresa selecionada) não é limitada; com uma empresa selecionada vê o que o
cliente vê. Cada alteração de plano fica registada na auditoria (`tenant_plan_changed`).

## 2. Newsletters (Brevo, Mailchimp, Klaviyo)

Menu **Marketing digital › Newsletters**. Ligação por **chave de API da conta do cliente**, guardada cifrada.

| Plataforma | Onde obter | Dados lidos |
|---|---|---|
| Brevo | Definições › SMTP & API › Chaves de API (v3) | Campanhas enviadas com `globalStats`, listas |
| Mailchimp | Perfil › Extras › API keys (o prefixo do servidor, ex. `us21`, é deduzido da chave) | Relatórios de campanhas (inclui receita de e-commerce quando existe), audiências |
| Klaviyo | Definições › Chaves de API privadas (leitura de campanhas e listas, escrita de subscrições) + ID da métrica de conversão (ex. «Placed Order») | Relatório de valores das campanhas (últimos 12 meses), listas |

Regras:
- **O CRM nunca cria nem envia campanhas.** Só lê estatísticas e listas.
- Os números são os que a plataforma devolve; o que a plataforma não fornece aparece como «—» (nunca estimado).
- **Enviar contactos para uma lista**: só contactos com email, **consentimento de marketing explícito** e fora da
  **lista de exclusões**. Em **modo de teste** (por omissão) o envio é apenas simulado. O modo de produção exige
  confirmação e um teste de ligação bem-sucedido. No Mailchimp, quem se descadastrou não é reativado.
- **Exclusões**: adicionar à mão, importar CSV/Excel (coluna «email») e exportar. Têm prioridade sobre o consentimento.

## 3. Infinity Response

A Infinity Response é uma plataforma em marca branca da **HighLevel** (parceira HighLevel). Não existe documentação
de API própria da Infinity Response; a integração usa **apenas** a API oficial da HighLevel/LeadConnector
(<https://marketplace.gohighlevel.com/docs>), que é a que serve as subcontas da Infinity Response:

| Ação | Endpoint oficial |
|---|---|
| Testar ligação / importar contactos (só leitura) | `POST https://services.leadconnectorhq.com/contacts/search` |
| Enviar contactos novos ou alterados | `POST https://services.leadconnectorhq.com/contacts/upsert` |

Cabeçalhos: `Authorization: Bearer <token de integração privada>` e `Version` (por omissão `v3`, configurável).

### Configurar (menu Administração › Infinity Response)
1. Na subconta do cliente na Infinity Response: **Definições › Integrações privadas › Criar** um token com
   permissão de **contactos (leitura e escrita)**. Copie também o **Location ID** da subconta.
2. No CRM, cole o Location ID e o token e clique **Testar ligação**.
3. **Importar agora** junta os contactos da Infinity Response ao CRM (sem duplicados: por ID, email ou telefone).
4. **Enviar contactos** começa em modo de teste (só conta o que seria enviado). Para enviar de facto, ative o modo de
   produção (com confirmação).

Sem token (ou se a conta não tiver acesso à API), a integração fica **pendente** e funciona por:
- **Ficheiros CSV/Excel**: importar a exportação de contactos da Infinity Response e exportar do CRM no mesmo
  formato (colunas configuráveis em «Mapeamento de colunas»).
- **Webhook autorizado**: num workflow da Infinity Response, ação «Webhook» (POST) para
  `<PUBLIC_BASE_URL>/api/v1/public/infinity/<chave>` com o cabeçalho `X-DX-Webhook-Token: <segredo>`. Campos aceites:
  `contact_id`, `first_name`, `last_name`, `email`, `phone`, `tags` (ou os nomes da API). Só funciona depois de o
  CRM estar publicado com HTTPS ([publicacao.md](publicacao.md)).

### Estados, etiquetas, duplicados e ciclos
- O estado da lead no CRM segue como etiqueta (por omissão `dx-nova`, `dx-contactada`, `dx-qualificada`,
  `dx-perdida`, `dx-cliente`, editáveis). Quando uma destas etiquetas chega da Infinity Response, o estado da lead é
  atualizado no CRM.
- Dados que o CRM já tem não são apagados por dados vindos de fora; etiquetas são acrescentadas. As etiquetas
  existentes na Infinity Response são preservadas no envio.
- Cada contacto fica ligado ao ID externo (`external_contact_links`). Uma impressão digital dos dados trocados impede
  reenviar o que acabou de chegar (sem ciclos) e reenviar o que não mudou.

## 4. Anexos no Messenger e Instagram

Os anexos passam a ser enviados também no Messenger e no Instagram (documentação oficial da Meta: Attachment Upload
API). O ficheiro é carregado em `/{page-id}/message_attachments` e enviado pelo `attachment_id` (Instagram:
`MEDIA_SHARE`). Limites validados antes do envio, também em modo de teste: imagens até 8 MB; vídeo, áudio e
ficheiros até 25 MB; no Instagram só PNG/JPEG/GIF, PDF, áudio (AAC, M4A, WAV, MP4) e vídeo (MP4, OGG, AVI, MOV,
WEBM). Nomes de ficheiro com acentos são convertidos para ASCII (exigência da Meta).
