# Manual de utilização — DX-CRM

## Entrar

Abra http://localhost:3000 e entre com o email e a palavra-passe. Se tiver a autenticação de dois fatores (2FA)
ativa, introduza a seguir o código de 6 dígitos da aplicação (ou um código de recuperação em «Perdi o acesso à
aplicação»). Após várias palavras-passe erradas a conta fica bloqueada durante alguns minutos.

Esqueceu-se da palavra-passe? Use **Esqueci-me da palavra-passe**: recebe uma ligação por email (se o email do
sistema estiver configurado) ou peça ao administrador uma ligação de redefinição.

Em **Configurações** pode alterar a palavra-passe, ativar a 2FA, gerar novos códigos de recuperação e ver ou
terminar as sessões abertas noutros dispositivos. Detalhes em [seguranca.md](seguranca.md).

## Perfis

| Perfil | O que vê e faz |
|---|---|
| Super Administrador | todas as empresas, utilizadores, auditoria e configuração global |
| Gestor de Conta DX | só as empresas que lhe foram atribuídas |
| Administrador do Cliente | a sua empresa: funis, colunas, webhooks, utilizadores |
| Comercial | leads e oportunidades atribuídas a si (ou sem responsável) |
| Consulta | apenas leitura |

## Empresa ativa

No topo, o seletor de empresa define a que cliente pertencem os dados apresentados. O Super Administrador e o
Gestor de Conta podem escolher **Todas as empresas** para ver o dashboard consolidado. Empresas de
demonstração aparecem com a faixa **DEMONSTRAÇÃO**.

## Dashboard

- Escolha o período (hoje, ontem, últimos 7/30 dias, mês atual, mês anterior, trimestre, ano, personalizado) e a comparação
  (período anterior ou ano anterior).
- Os indicadores (leads, oportunidades, ganhos, perdidos, valor, conversão, tempo de resposta…) mostram a variação.
  Clique num indicador para abrir a lista de registos que o compõem.
- Os indicadores de marketing (investimento, CPL, CPA, ROAS) só aparecem quando existem dados de investimento.
  Sem dados, a aplicação diz "Sem dados" — nunca inventa valores.
- **Editar layout**: arraste os widgets, remova-os ou adicione outros; pode guardar vários dashboards.
- Filtro **Estado da lead** e novos widgets: Objetivos, Agenda (próximas reuniões e tarefas) e Distribuição de oportunidades.
  O indicador Reuniões conta as reuniões registadas no período (exceto canceladas).

## Leads

Lista de todas as entradas (formulários, webhooks, Rafael, manual) com filtros por estado, origem, canal,
responsável e período. Clique numa lead para abrir a ficha com 12 separadores: Informação Geral (com campos
personalizados), Histórico, Conversas, Oportunidades (editar valor, data prevista de fecho, próxima ação e campos
personalizados), Tarefas, Reuniões, Documentos, Propostas, Vendas, IA, Origem e Atribuição e Consentimentos.
Os separadores de módulos ainda não disponíveis indicam a fase em que chegam. **Nova lead** cria contacto, lead e
oportunidade de uma só vez.

## Contactos: importar e exportar

- **Exportar** (Contactos, Empresas, Oportunidades, Funil): CSV (separador `;`, abre no Excel) ou Excel `.xlsx`.
- **Importar** (Contactos): carregue um CSV ou Excel (até 5 MB / 5000 linhas), confirme o mapeamento das colunas
  (sugerido automaticamente, incluindo campos personalizados), escolha opcionalmente um funil e coluna para criar
  oportunidades e etiquetas. Clique **Simular** para ver o resultado sem gravar; só depois fica disponível
  **Importar**. Contactos existentes (mesmo email/telefone) são atualizados, não duplicados.

## Empresas

Contas B2B que agrupam os contactos da mesma organização. A lista mostra contactos, oportunidades abertas,
pipeline aberto e vendas ganhas. Na ficha pode editar os dados (NIF, setor, dimensão, website…), ligar contactos e
ver as oportunidades. Escrever um nome de empresa num contacto liga-o à empresa existente ou cria-a. Uma empresa
só pode ser eliminada sem contactos ligados.

## Campos personalizados

Em **Administração → Campos personalizados** (administradores) crie campos para contactos, empresas ou
oportunidades: texto, texto longo, número, moeda, data, lista, seleção múltipla, checkbox, URL e fórmula
(ex.: `mensalidade * duracao_meses`, só com + − × ÷ e campos numéricos). Arraste para ordenar, use o olho para
ocultar e arquive campos que já não usa (podem ser repostos). Campos de oportunidade podem aplicar-se só a um
funil e podem ser mostrados nos cartões do Kanban.

## Funil Comercial (Kanban)

- Arraste os cartões entre colunas. Cada mudança fica registada no histórico.
- Se a coluna de destino exigir campos (ex.: valor estimado) ou for "Perdido" (motivo obrigatório), aparece
  um formulário antes de concluir.
- Se outra pessoa alterou o mesmo cartão entretanto, a aplicação avisa e recarrega (sem perder dados).
- **Gerir colunas**: criar, renomear, mudar cor, probabilidade, prazo máximo, campos obrigatórios, reordenar e
  arquivar (com transferência dos cartões para outra coluna).
- **Campos do cartão**: escolha que informação aparece em cada cartão.
- Pode ter vários funis por empresa, duplicá-los e definir o funil predefinido.
- A vista **Lista** permite mover várias oportunidades de uma vez, com pré-visualização antes de confirmar.
- A vista **Tabela** mostra as oportunidades em colunas ordenáveis (incluindo campos personalizados) e a vista
  **Calendário** distribui-as por data prevista de fecho ou data da próxima ação.
- **Permissões do funil** (menu ⋯): toda a equipa ou apenas utilizadores selecionados. Administradores e
  gestores de conta veem sempre todos os funis.
- Em cada coluna pode definir um **responsável automático**, atribuído às oportunidades sem responsável que
  entram nessa coluna.

## Webhooks

Em **Automação → Webhooks** (administradores) crie um endpoint para cada formulário ou fonte, escolha o funil e
a coluna de entrada, etiquetas e distribuição rotativa por comerciais. Use **Testar** para validar um payload
sem criar registos. Detalhes em [integracoes.md](integracoes.md).

## Tarefas

Menu **Tarefas**: crie tarefas, chamadas, emails ou lembretes com prioridade, data limite (hora de Lisboa),
responsável e ligação a um contacto/oportunidade. Use os filtros Em atraso, Hoje e Esta semana. Uma tarefa com
**Repetir** (diária, semanal, mensal) cria a próxima ocorrência quando é concluída. Os comerciais só veem as suas
tarefas e as das suas oportunidades.

## Calendário e reuniões

Menu **Calendário**: vistas Dia, Semana, Mês e Agenda, com reuniões e (opcionalmente) tarefas. Clique numa hora
livre para agendar. Cada reunião tem estado (agendada, realizada, cancelada, falta) e resultado, e pode ser
descarregada em **.ics** para importar no Google Calendar ou Outlook. A sincronização automática com esses
calendários está pendente de credenciais (Integrações). Na ficha da lead, os separadores Tarefas e Reuniões
mostram e criam registos desse contacto.

## Relatórios

Menu **Business Intelligence → Relatórios**: escolha período, comparação, clientes (Gestor de Conta e Super
Administrador podem juntar vários), filtros e blocos (indicadores, gráficos, tabelas, comentários). Adicione um
logótipo (PNG/JPEG até 300 KB), **Pré-visualizar** e exporte em **PDF, Excel ou CSV**. Guarde a configuração
como template para reutilizar ou duplicar. Dados de demonstração são assinalados no PDF.

## Objetivos, Comparação, Rentabilidade e Vendas

- **Objetivos**: metas mensais, trimestrais ou anuais da empresa ou de um comercial (leads, oportunidades,
  negócios ganhos, receita, reuniões…). O realizado é calculado a partir do CRM. Só administradores criam metas.
- **Comparação de períodos**: dois períodos lado a lado (anterior, homólogo ou personalizado) com variação.
- **Rentabilidade**: investimento, leads, ganhos, receita, CPL, CPA e ROAS por campanha ou origem.
- **Vendas**: negócios ganhos no período, evolução mensal e lista detalhada.

## Propostas

Menu **CRM → Propostas** ou separador **Propostas** da ficha do contacto. Cada proposta pertence a uma
oportunidade e recebe o número `PROP-AAAA-NNNN`. Linhas com quantidade, preço, desconto (%) e IVA (0, 6, 13 ou
23 %); os totais são calculados no servidor. Estados: Rascunho → Enviada → Aceite/Recusada (com nota da decisão);
"Expirada" aparece quando a validade passa sem decisão. Só os rascunhos são editáveis. O DX-CRM **não envia
emails**: descarregue o PDF, envie-o pelo seu email e marque a proposta como enviada.

## Documentos e campo "Ficheiros"

Separador **Documentos** na ficha do contacto (pode associar a uma oportunidade) e na ficha da empresa.
Formatos aceites: PDF, imagens, Office/LibreOffice, CSV e TXT, até 15 MB (`MAX_UPLOAD_MB`). O conteúdo é
verificado e os ficheiros ficam no volume `uploads` (incluído nas cópias de segurança). Só o autor ou um
administrador elimina. O tipo de campo personalizado **Ficheiros** permite anexar até 10 documentos a um campo;
retirar um ficheiro do campo não o apaga do separador Documentos.

## Formulários (administradores)

**Marketing digital → Formulários**: crie o formulário (campos, consentimento, mensagem de sucesso ou página de
agradecimento, funil/coluna de destino, comerciais em rotação) e copie o código em **Código e pré-visualização**.
O script recomendado ajusta a altura e passa as UTMs, gclid/fbclid e o visitante do tracking. Indique os domínios
do site em "Domínios autorizados". Atenção: enviar a pré-visualização cria uma lead real.

## Tracking e UTMs (administradores)

**Marketing digital → Tracking e UTMs**: crie um site, copie o código para o `<head>` (ou uma tag HTML no GTM) e
indique os domínios. Com "Exigir consentimento", nada é registado sem autorização do banner de cookies. A ficha
do contacto mostra a primeira e a última visita (separador Origem e Atribuição).

## Conversões offline (administradores)

**Marketing digital → Conversões offline**: configure as ações do Google Ads e os eventos da Meta. Quando uma
oportunidade chega à fase qualificada ou é ganha, o evento é preparado **em modo de teste** (não é enviado).
Use "Pré-visualizar" para ver o que seria enviado e porquê um evento seria ignorado (sem consentimento, sem gclid…).
Para enviar de verdade: ligue a conta Google em Integrações, escolha a conta e as ações de conversão na lista,
cole o token da Conversions API da Meta e mude o modo para **Produção** (o CRM indica o que falta e pede
confirmação). Os eventos ficam "Na fila" e são enviados automaticamente; "Enviar agora" força o envio.

## Integrações e marketing digital (administradores)

**Configuração → Integrações**, com a empresa escolhida: **Ligar conta Google** / **Ligar conta Meta** abre a
página da plataforma para autorizar. No regresso, o CRM lista as propriedades, contas, sites e fichas a que a conta
tem acesso; marque os que pertencem ao cliente e use **Sincronizar agora** (30, 90 ou 365 dias) para o histórico.
Depois a sincronização é automática. Os dados aparecem em **Marketing digital**: Marketing Overview, Google
Analytics, Google Ads, Meta Ads, Search Console e SEO, Google Business Profile e Facebook e Instagram, com seletor
de período. Sem ligação, cada página indica que não está ligada.

## Caixa de entrada

**Comunicações → Caixa de Entrada** junta as conversas de WhatsApp, Messenger, Instagram, email e chat do website
(também há uma entrada por canal no menu). Três painéis:

- **Esquerda:** lista com pesquisa e filtros (Minhas, Sem responsável, Por ler, estado). O número laranja indica
  mensagens por ler, que também aparecem nos cartões do Kanban.
- **Centro:** histórico e resposta. Escreva `/` para usar uma resposta rápida, anexe ficheiros (WhatsApp, email,
  chat) ou use **Nota interna** (só a equipa vê). No WhatsApp, fora das 24 h, use **Modelo**.
- **Direita:** contacto, oportunidade (pode associar outra do mesmo contacto), outras conversas e janela de resposta.

No topo da conversa escolha o estado, o responsável e **Transferir para agente** / **Assumir conversa**. A faixa azul
indica quando o canal está em modo de teste: a resposta fica registada mas não é enviada. Na ficha do contacto, o
separador **Conversas** lista as conversas e permite iniciar uma por WhatsApp (com modelo) ou email.
**Histórico de Comunicações** mostra todas as mensagens com filtros por canal, sentido, texto e datas.

## Canais (administradores)

**Comunicações → Canais**: criar e editar canais, testar a ligação, sincronizar modelos do WhatsApp, ler o email
agora, ativar o modo de produção (com confirmação) e gerir as respostas rápidas. Guia:
[canais-comunicacao.md](canais-comunicacao.md).

## O meu calendário

**Configurações → O meu calendário**: ligue o Google Calendar ou o Outlook. As reuniões de que é responsável
passam a aparecer no seu calendário (sem convidados: os contactos não recebem nada).

## Rafael IA

**Inteligência Artificial → Rafael IA**: leads recebidas do Rafael e, para administradores, chaves de API
(permissões, funil de entrada, comerciais em rotação; o token só é mostrado uma vez), conversas, registo de ações
e referência da API. Na ficha do contacto, separador **Inteligência Artificial**, qualquer comercial pode
**Assumir conversa**: o Rafael fica em pausa para esse contacto até alguém carregar em **Retomar agente**.

## Newsletters

**Marketing digital › Newsletters**: estatísticas das campanhas enviadas na Brevo, Mailchimp ou Klaviyo (taxas
sobre emails entregues; conversões e receita só quando a plataforma as fornece), listas, envio de contactos com
consentimento para uma lista (simulado em modo de teste) e **Exclusões** (emails que nunca são enviados). Os
administradores ligam as contas no separador **Ligações**. O CRM nunca cria nem envia campanhas.

## Infinity Response (administradores)

**Administração › Infinity Response**: ligação pela API oficial HighLevel (Location ID + token de integração
privada), importar e enviar contactos, ficheiros CSV/Excel, webhook autorizado e mapeamento de estados e colunas.
Ver [planos-newsletters-infinity.md](planos-newsletters-infinity.md).

## Planos e módulos (Super Administrador)

**Administração › Clientes › Plano e módulos**: Base, Pro, Premium ou Personalizado. Os utilizadores do cliente só
veem os módulos contratados; os restantes mostram «Módulo não incluído no plano» e são recusados pelo servidor.
Retirar um módulo não apaga dados.

## Automações, notificações e relatórios agendados

**AUTOMAÇÕES › Workflows**: criar workflows no editor visual ou a partir de modelos, testar com «Testar agora» e
consultar o histórico. Começam desativados e em modo de teste. **Follow-ups** reúne os de seguimento. No Kanban,
o menu «…» de cada coluna tem **Automações e alertas**. O sino no topo abre as notificações; **Relatórios
agendados** gera relatórios PDF/Excel/CSV automaticamente. Detalhes em [automacoes.md](automacoes.md).

## Inteligência Artificial local

**Inteligência Artificial › Assistente de IA**: perguntas sobre os dados da empresa ativa (ex.: «Que oportunidades
estão em risco?»). A resposta indica que consultas usou e mostra os dados. **Consultas diretas** funciona sem o
modelo. **Base de Conhecimento**: documentos para o assistente e o Rafael. **Lead Scoring**, **Insights de IA** e
**Agentes Virtuais**; em Business Intelligence, **Monitorização de KPI**. Na ficha do contacto (separador
Inteligência Artificial): **Resumir contacto** e **Sugerir follow-up**; nas reuniões: **Resumir com IA**; no
Google Business Profile: **Sugerir resposta com IA** (aprovar e, para administradores, publicar); no Search
Console: **Recomendações SEO**. Nada é enviado ou publicado sem uma pessoa decidir. Detalhes em [ia.md](ia.md).

## Segurança, privacidade e sistema (administradores)

- **Permissões** — o que cada perfil pode fazer.
- **Segurança** — estado da 2FA, sessões e bloqueios de cada utilizador; desbloquear, terminar sessões, repor a
  2FA e gerar ligações de redefinição de palavra-passe; eventos de segurança e lista «Preparação para produção».
- **Privacidade e RGPD** — políticas de retenção (com simulação) e registo de eliminações. A exportação e a
  eliminação dos dados de uma pessoa fazem-se na ficha do contacto, separador **Consentimentos**.
- **Auditoria** — registo das ações sensíveis e alterações comerciais.
- **Monitorização do sistema** (Super Administrador) — estado da base de dados, Redis, worker, Qdrant e Ollama,
  filas, sessões e cópias de segurança.

Ver [seguranca.md](seguranca.md), [backups.md](backups.md) e [publicacao.md](publicacao.md).
