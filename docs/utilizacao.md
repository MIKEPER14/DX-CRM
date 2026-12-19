# Manual de utilização — DX-CRM (Fases 1 a 3)

## Entrar

Abra http://localhost:3000 e entre com o email e a palavra-passe. Após 10 tentativas num minuto (por email ou
endereço IP) o acesso fica bloqueado durante esse minuto. Em **Configurações** pode alterar a palavra-passe e terminar todas as sessões.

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

## Módulos futuros

Os itens do menu marcados com o número da fase abrem a página "Módulo ainda não disponível" — não têm
funcionalidade simulada.
