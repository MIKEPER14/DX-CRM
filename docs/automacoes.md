# Automações comerciais, notificações e relatórios agendados (Fase 8)

Módulo **Automações** (planos Pro, Premium ou Personalizado com o módulo ativo). Menu **AUTOMAÇÕES › Workflows** e
**Follow-ups**, **VISÃO GERAL › Centro de notificações** e **RELATÓRIOS › Relatórios agendados**.

## Como funciona

1. Algo acontece no CRM (nova lead, mudança de coluna, mensagem recebida…). O evento só é registado se a empresa
   tiver pelo menos um workflow ativo para esse gatilho.
2. O evento entra numa **fila persistente** na base de dados (`workflow_events`). Não se perde se o servidor reiniciar.
3. O serviço **worker** (`python -m app.worker`, contentor `worker` no Docker) recolhe os eventos, verifica o gatilho
   e as condições de cada workflow e executa as ações. Cada execução fica no **Histórico de execuções**, passo a passo.
4. A cada 10 minutos o worker também procura oportunidades sem resposta, cartões com tempo máximo excedido na coluna
   e alertas de marketing; a cada 5 minutos gera os relatórios agendados que estão na hora.

## Editor visual

Feito com React Flow. Blocos ligados entre si:

- **Gatilho** (um por workflow): Nova lead · Alteração de coluna Kanban · Tempo máximo na coluna excedido · Nova
  mensagem · Alteração de Lead Scoring (limiar) · Reunião agendada · Proposta enviada · Negócio ganho · Negócio
  perdido · Ausência de resposta (X horas) · Nova avaliação Google (estrelas máximas) · Alerta de marketing.
- **Condição** (saídas **Sim** e **Não/Senão**; regras ligadas por **E** ou **OU**): valor, origem, campanha, tag,
  comercial, data, horário, dia da semana, estado, coluna, consentimento, lead score, email/telefone, avaliação…
- **Ações**: criar tarefa · notificação · email autorizado · WhatsApp autorizado · ativar agente virtual · adicionar
  ou remover tag · alterar responsável · mover cartão · atualizar campo · webhook · criar oportunidade.
- **Aguardar** (minutos, horas ou dias, até 180 dias).

Os textos aceitam variáveis como `{{contact.name}}`, `{{contact.first_name}}`, `{{opportunity.title}}`,
`{{opportunity.value}}`, `{{stage.name}}` e `{{owner.name}}`.

Ao guardar, o servidor valida o desenho: um único gatilho, todas as ligações válidas, sem ciclos no desenho e no
máximo 60 blocos.

## Modo de teste e modo de produção

- Todo o workflow novo começa **desativado** e em **modo de teste**: corre a sério dentro do CRM, mas as ações
  externas (email, WhatsApp, webhook, agente virtual) só são **simuladas** e registadas no histórico.
- **Testar agora** corre o workflow sobre um contacto ou oportunidade à escolha, só em simulação: não altera nada.
- **Passar a produção** só por administradores, com confirmação explícita e registo na auditoria. Se outra pessoa
  alterar um workflow com ações externas, volta a modo de teste até ser novamente autorizado.
- **Empresas e dados de demonstração nunca enviam nada**, mesmo em produção.

Envios autorizados, mesmo em produção:

- Email e WhatsApp passam pelas regras da caixa de entrada (só contactos com consentimento de marketing, fora da
  lista de exclusões; canal em modo de teste continua a simular; regra das 24 h e modelos aprovados no WhatsApp).
- Webhooks só para endereços `https` públicos (endereços internos e privados são recusados) e assinados com
  `X-DX-Signature: sha256=<HMAC do corpo>` usando o segredo do workflow (botão «Ver segredo de assinatura» no bloco do webhook). Cabeçalhos
  `X-DX-Event` e `X-DX-Delivery` (id da execução). Corpo JSON com `event`, `workflow`, `run_id`, `sent_at`,
  `tenant`, `opportunity` e `contact`.
- «Ativar agente virtual» retoma o agente (Rafael) nas conversas do contacto que estavam em pausa.

## Controlo de erros e prevenção de ciclos

- Cada ação corre isolada: se falhar, a execução fica **Com erro**, o passo mostra o motivo e os administradores
  recebem uma notificação. As ações anteriores mantêm-se.
- Um workflow **nunca volta a correr na mesma cadeia** de eventos que ele próprio provocou («Ciclo detetado»).
- No máximo **5 automações encadeadas**, **80 passos** por execução e **20 execuções por hora** para o mesmo
  workflow e o mesmo registo. Os bloqueios ficam no histórico como **Bloqueada**, com o motivo.
- Execuções em espera podem ser canceladas no histórico.

## Automações por coluna (Kanban)

No menu «…» de cada coluna do funil: **Automações e alertas**. Mostra os workflows dessa coluna e permite criar a
partir de modelos: «ao entrar, criar tarefa» e «alerta de tempo máximo excedido» (usa o tempo máximo da coluna ou o
número de dias indicado).

## Follow-ups

**AUTOMAÇÕES › Follow-ups** reúne os workflows do tipo follow-up (ausência de resposta, reativação de negócios
perdidos…) e os modelos prontos.

## Alertas de marketing

Gatilho «Alerta de marketing», com dados reais das plataformas ligadas (Fase 5):
gasto sem conversões (≥ 50 € em 7 dias), aumento do custo por aquisição, queda de tráfego (GA4) e falha de
sincronização. Cada alerta é emitido no máximo uma vez por período. Sem plataformas ligadas, não há alertas.

## Centro de notificações

Sino no topo da página e página **Centro de notificações**: notificações dos workflows, erros de automações,
relatórios gerados e alertas. Cada utilizador só vê as suas; marcar como lida uma a uma ou todas.

## Relatórios agendados

**RELATÓRIOS › Relatórios agendados**: escolher o relatório, o formato (PDF, Excel ou CSV), a frequência (diária,
semanal ou mensal, hora de Lisboa) e os destinatários (só utilizadores do CRM com acesso à empresa).

- Em **modo de teste** o relatório é gerado e guardado no histórico de envios (para descarregar), sem enviar email.
- Em **produção** (só administradores) envia por email através de um canal de email da empresa que esteja em
  produção. Acrescentar destinatários volta a pôr o agendamento em modo de teste. Empresas demo nunca enviam.

## Sincronização automática das newsletters

O worker atualiza as estatísticas de Brevo, Mailchimp e Klaviyo a cada 12 horas
(`NEWSLETTER_SYNC_INTERVAL_MINUTES`, respeitando os limites da Klaviyo). Continua disponível a sincronização manual.

## Variáveis de ambiente

| Variável | Omissão | Função |
|---|---|---|
| `AUTOMATION_POLL_SECONDS` | 5 | intervalo da fila de eventos |
| `AUTOMATION_SCAN_INTERVAL_MINUTES` | 10 | follow-ups, tempo na coluna e alertas de marketing |
| `REPORT_SCHEDULE_INTERVAL_MINUTES` | 5 | relatórios agendados |
| `NEWSLETTER_SYNC_INTERVAL_MINUTES` | 720 | estatísticas das newsletters |

`0` desliga a tarefa. No Docker, as tarefas em segundo plano correm só no serviço `worker`
(`SCHEDULER_ENABLED=false` no `backend`).
