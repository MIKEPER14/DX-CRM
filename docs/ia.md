# Inteligência Artificial local (Fase 9)

O DX-CRM usa modelos de IA que correm **no próprio servidor** (Ollama). Por omissão nenhum dado sai do computador
e não há custos por pedido. A IA está no módulo **«Inteligência Artificial local»** (`ia`), incluído no plano
Premium e disponível nas empresas «Sem restrições».

## O que faz

| Funcionalidade | Onde | Notas |
|---|---|---|
| Assistente de dados | Inteligência Artificial › Assistente de IA | Perguntas em linguagem natural sobre a empresa ativa |
| Consultas diretas | Assistente de IA › Consultas diretas | As mesmas consultas, sem modelo (funcionam com o Ollama desligado) |
| Base de Conhecimento (RAG) | Inteligência Artificial › Base de Conhecimento | Textos, PDF, DOCX, TXT, MD e CSV; pesquisa semântica |
| Resumo do contacto e sugestão de follow-up | Ficha do contacto › Inteligência Artificial | Guardar nas notas ou criar tarefa, sempre depois de rever |
| Resumo de reuniões | Calendário › reunião › «Resumir com IA» | Decisões e próximos passos → tarefas |
| Resposta a avaliações Google | Marketing › Google Business Profile | Rascunho → aprovação → publicação (só administradores) |
| Recomendações SEO | Marketing › Search Console e SEO | Só com dados reais do Search Console (28 dias) |
| Lead Scoring | Inteligência Artificial › Lead Scoring | Regras transparentes + qualificação do Rafael |
| Insights de IA | Inteligência Artificial › Insights de IA | Regras diárias + resumo executivo pelo modelo |
| Monitorização de KPI | Business Intelligence › Monitorização de KPI | Limites por indicador com notificação |
| Agentes Virtuais | Inteligência Artificial › Agentes Virtuais | Visão geral dos agentes ligados por API |

## Regras de segurança

- **Sem SQL livre.** O modelo só pode pedir uma de 12 consultas predefinidas no backend
  (`services/ai_tools.py`): resumo comercial, rentabilidade por campanha, leads por contactar, desempenho por
  comercial, variação do CPL, oportunidades em risco, previsão de vendas, avaliações negativas, pesquisa orgânica,
  tarefas em atraso, procurar contacto e base de conhecimento. Os argumentos são validados (campos extra são
  recusados) e as consultas correm com o RLS da empresa ativa e as permissões do utilizador.
- **Sem acesso cruzado.** O assistente só vê a empresa ativa. A pesquisa na Base de Conhecimento filtra por
  empresa no Qdrant **e** volta a ler os excertos do PostgreSQL com RLS (dupla verificação).
- **Os dados não são instruções.** O conteúdo das consultas e dos documentos é passado ao modelo como dados.
- **Aprovação humana.** Nada gerado pela IA é enviado a clientes ou publicado automaticamente. As respostas a
  avaliações exigem aprovação e um administrador para publicar; em empresas de demonstração nunca são publicadas.
- **Nunca inventar números.** As respostas mostram as tabelas de dados usadas («Ver dados»), marcadas
  «Dados do CRM»; o texto do modelo é marcado «Gerado por IA».
- **Fornecedor externo só com autorização.** Se configurar `AI_PROVIDER=openai` com um serviço externo, cada
  empresa tem de autorizar o envio de dados em Assistente de IA › Configuração. Um administrador pode também
  desligar a IA para uma empresa.
- Conversas privadas por utilizador; todas as decisões sobre sugestões ficam na auditoria.

## Instalação no Windows 11 (RTX 5070 Ti)

Recomendado: **Ollama instalado no Windows** (usa a GPU diretamente).

1. Instale o Ollama a partir de https://ollama.com e abra um terminal:
   ```powershell
   ollama pull qwen3:14b
   ollama pull bge-m3
   ```
   `qwen3:14b` (~9 GB) cabe nos 16 GB da RTX 5070 Ti e suporta ferramentas; `bge-m3` é o modelo de pesquisa
   multilingue (bom em português).
2. No `.env` do DX-CRM:
   ```
   OLLAMA_URL=http://host.docker.internal:11434
   ```
3. `docker compose up -d --build` (o Qdrant arranca automaticamente, sem portas publicadas).
4. Em Assistente de IA, a faixa verde «IA local pronta» confirma a ligação.

Alternativa: **Ollama em Docker**, com GPU:

```powershell
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ai up -d --build
docker compose exec ollama ollama pull qwen3:14b
docker compose exec ollama ollama pull bge-m3
```

(com `OLLAMA_URL=http://ollama:11434`, o valor por omissão). Exige o suporte de GPU do Docker Desktop com WSL2.

Outros modelos: altere `AI_CHAT_MODEL` / `AI_EMBED_MODEL` e reinicie (`docker compose up -d`). Ao mudar o modelo
de pesquisa, use «Indexar de novo» nos documentos (cada modelo tem a sua coleção no Qdrant). Respostas lentas:
experimente `AI_THINK=false` ou um modelo mais pequeno (ex.: `qwen3:8b`).

## Variáveis (.env)

| Variável | Por omissão | Para quê |
|---|---|---|
| `AI_PROVIDER` | `ollama` | `ollama` ou `openai` (API compatível) |
| `OLLAMA_URL` | `http://ollama:11434` | Endereço do Ollama |
| `AI_CHAT_MODEL` / `AI_EMBED_MODEL` | `qwen3:14b` / `bge-m3` | Modelos |
| `AI_EXTERNAL_BASE_URL` / `AI_EXTERNAL_API_KEY` | — | Só com `AI_PROVIDER=openai` |
| `AI_TIMEOUT_SECONDS` | `180` | Tempo máximo por pedido |
| `AI_THINK` | — | `true`/`false` para modelos com raciocínio |
| `AI_MAX_TOOL_ROUNDS` | `4` | Voltas de consultas por pergunta |
| `QDRANT_URL` / `QDRANT_COLLECTION` | `http://qdrant:6333` / `dx_knowledge` | Base vetorial |
| `AI_INSIGHTS_INTERVAL_MINUTES` | `1440` | Insights diários (0 desliga) |
| `LEAD_SCORING_INTERVAL_MINUTES` | `60` | Recálculo do lead scoring |
| `KPI_MONITOR_INTERVAL_MINUTES` | `60` | Verificação dos monitores de KPI |

A indexação dos documentos e as tarefas periódicas correm no serviço `worker`.

## Lead Scoring

Pontuação de 0 a 100 para cada oportunidade aberta: email, telefone, consentimento, empresa, orçamento, valor,
mensagens recebidas, reunião, proposta, interação recente (ou ausência há mais de 30 dias), probabilidade da fase
e pontos por origem. Todos os pesos são editáveis por empresa. Se o Rafael qualificar a lead
(`POST /api/v1/agent/opportunities/{id}/score` ou `/qualify`), a pontuação final combina as regras com a do
agente (peso configurável, 50 % por omissão). Faixas: quente ≥ 70, morna 40–69, fria < 40. Alterações de 10 pontos
ou de faixa ficam no histórico e disparam o gatilho «Alteração de Lead Scoring» dos workflows.

## Base de Conhecimento e o Rafael

Os documentos são divididos em excertos (~900 caracteres), convertidos em vetores com o modelo de pesquisa e
guardados no Qdrant com a empresa. O assistente usa-os através da consulta «base de conhecimento». O Rafael pode
pesquisar com uma chave com a permissão `knowledge:read`:

```
GET /api/v1/agent/knowledge/search?q=horário de funcionamento&limit=5
Authorization: Bearer dxa_…
```

## Resolução de problemas

| Mensagem | Solução |
|---|---|
| «Não foi possível ligar ao servidor de IA (Ollama)» | Confirme que o Ollama está a correr e o `OLLAMA_URL` |
| «Modelos em falta: … Execute: ollama pull …» | Instale o modelo indicado |
| Documento com estado «Erro» | Veja a mensagem na lista; corrija e use «Indexar de novo» |
| «Qdrant indisponível» | `docker compose ps qdrant`; a pesquisa volta quando o serviço estiver ativo |
