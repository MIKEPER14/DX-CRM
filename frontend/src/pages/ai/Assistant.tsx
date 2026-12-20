import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Database, MessageSquarePlus, Play, Send, Settings2, Trash2, User, Wrench } from "lucide-react";
import { toast } from "sonner";
import { AiStatusBanner, ToolResultView } from "@/components/ai/ToolResult";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Empty, Field, Input, PageHeader, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { aiReady, useAiStatus, type AiConversationT, type AiMessageT, type ToolResult } from "@/lib/ai";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useSession } from "@/state/session";

interface ToolDef {
  name: string;
  label: string;
  description: string;
  example: string | null;
  parameters: { properties?: Record<string, { type?: string; enum?: string[]; default?: unknown; description?: string }>; required?: string[] };
}
interface ConvResp { conversation: AiConversationT; messages: AiMessageT[] }

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const ENUM_LABELS: Record<string, string> = {
  hoje: "Hoje", ontem: "Ontem", "7d": "Últimos 7 dias", "30d": "Últimos 30 dias", mes_atual: "Mês atual",
  mes_anterior: "Mês anterior", trimestre: "Trimestre atual", ano: "Ano atual", anterior: "Período anterior",
  homologo: "Período homólogo", nenhum: "Sem comparação", atual: "Mês atual", proximo: "Próximo mês", roas: "ROAS",
  receita: "Receita", investimento: "Investimento", cpl: "CPL", vendas: "Vendas",
};
const ARG_LABELS: Record<string, string> = {
  periodo: "Período", comparar: "Comparar com", ordenar_por: "Ordenar por", limite: "Máximo de linhas", mes: "Mês",
  max_estrelas: "Até (estrelas)", texto: "Nome, email ou telefone", pergunta: "Pergunta",
};

type Tab = "conversa" | "consultas" | "config";

export default function AssistantPage() {
  const { isAdmin } = useSession();
  const [tab, setTab] = useState<Tab>("conversa");
  const status = useAiStatus();
  const tabs: { key: Tab; label: string }[] = [
    { key: "conversa", label: "Assistente" },
    { key: "consultas", label: "Consultas diretas" },
    ...(isAdmin ? [{ key: "config" as Tab, label: "Configuração" }] : []),
  ];
  return (
    <div className="space-y-4">
      <PageHeader
        title="Assistente de IA"
        subtitle="Perguntas em linguagem natural sobre os dados da empresa ativa. A IA só consulta o CRM através de ferramentas pré-definidas e validadas, nunca por SQL livre."
      />
      <RequireTenant>
        <AiStatusBanner status={status.data} loading={status.isLoading} />
        <Tabs<Tab> tabs={tabs} value={tab} onChange={setTab} />
        <div className="pt-2">
          {tab === "conversa" && <Chat ready={aiReady(status.data)} onDirect={() => setTab("consultas")} />}
          {tab === "consultas" && <DirectTools />}
          {tab === "config" && isAdmin && <AiSettingsPanel />}
        </div>
      </RequireTenant>
    </div>
  );
}

function useTools() {
  return useQuery({ queryKey: ["ai-tools"], queryFn: () => api<{ tools: ToolDef[]; quick_questions: string[] }>("/ai/tools"), staleTime: 600000 });
}

function Chat({ ready, onDirect }: { ready: boolean; onDirect: () => void }) {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const [active, setActive] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const tools = useTools();
  const convs = useQuery({ queryKey: ["ai-convs", tenantId], queryFn: () => api<AiConversationT[]>("/ai/conversations") });
  const conv = useQuery({
    queryKey: ["ai-conv", active],
    queryFn: () => api<ConvResp>(`/ai/conversations/${active}`),
    enabled: !!active,
  });
  useEffect(() => {
    setActive(null);
  }, [tenantId]);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [conv.data, pending]);

  const ask = useMutation({
    mutationFn: (q: string) =>
      active
        ? api<ConvResp>(`/ai/conversations/${active}/ask`, { method: "POST", body: { question: q } })
        : api<ConvResp>("/ai/conversations", { method: "POST", body: { question: q } }),
    onMutate: (q) => setPending(q),
    onSuccess: (r) => {
      // A resposta traz só as mensagens novas desta pergunta: juntar às que já estão no ecrã.
      qc.setQueryData<ConvResp>(["ai-conv", r.conversation.id], (old) =>
        old ? { conversation: r.conversation, messages: [...old.messages, ...r.messages] } : r,
      );
      setActive(r.conversation.id);
      setQuestion("");
      qc.invalidateQueries({ queryKey: ["ai-convs"] });
    },
    onError: (e) => toast.error(errMsg(e)),
    onSettled: () => setPending(null),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/ai/conversations/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) => {
      if (id === active) setActive(null);
      qc.invalidateQueries({ queryKey: ["ai-convs"] });
    },
  });
  const send = (q: string) => {
    const t = q.trim();
    if (t.length >= 2 && !ask.isPending) ask.mutate(t);
  };
  const messages = active ? (conv.data?.messages ?? []) : [];

  return (
    <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
      <Card className="h-fit p-2">
        <Button className="mb-2 w-full" variant="outline" onClick={() => setActive(null)}>
          <MessageSquarePlus className="h-4 w-4" /> Nova conversa
        </Button>
        {convs.isLoading ? (
          <Spinner />
        ) : (convs.data ?? []).length === 0 ? (
          <p className="px-2 py-3 text-xs text-muted">As suas conversas ficam aqui. Só o próprio utilizador as vê.</p>
        ) : (
          <ul className="space-y-0.5">
            {convs.data!.map((c) => (
              <li key={c.id} className="group flex items-center gap-1">
                <button
                  onClick={() => setActive(c.id)}
                  className={`flex-1 truncate rounded-md px-2 py-1.5 text-left text-sm hover:bg-black/5 dark:hover:bg-white/5 ${c.id === active ? "bg-black/5 font-medium dark:bg-white/10" : ""}`}
                  title={c.title}
                >
                  {c.title}
                  <span className="block text-[11px] font-normal text-muted">{fmtDateTime(c.updated_at)}</span>
                </button>
                <button
                  aria-label="Apagar conversa"
                  className="rounded p-1 text-muted opacity-0 hover:text-red-600 group-hover:opacity-100"
                  onClick={() => del.mutate(c.id)}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="flex min-h-[32rem] flex-col p-0">
        <div className="flex-1 space-y-4 overflow-y-auto p-4 scroll-thin">
          {messages.length === 0 && !pending && (
            <div className="space-y-3">
              <Empty title="Pergunte sobre os dados desta empresa" icon={<Bot className="h-8 w-8" />}>
                <p className="text-sm text-muted">
                  {ready
                    ? "Exemplos de perguntas:"
                    : "O modelo de IA não está disponível. Pode usar as consultas diretas, que funcionam sem IA."}
                </p>
              </Empty>
              {ready ? (
                <div className="flex flex-wrap justify-center gap-2">
                  {(tools.data?.quick_questions ?? []).map((q) => (
                    <button key={q} onClick={() => send(q)} className="rounded-full border px-3 py-1 text-xs hover:border-[var(--color-brand)]">
                      {q}
                    </button>
                  ))}
                </div>
              ) : (
                <div className="text-center">
                  <Button variant="outline" onClick={onDirect}><Wrench className="h-4 w-4" /> Abrir consultas diretas</Button>
                </div>
              )}
            </div>
          )}
          {conv.isLoading && active && <Spinner />}
          {messages.map((m) => <MessageBubble key={m.id} m={m} />)}
          {pending && (
            <>
              <MessageBubble m={{ id: "p", role: "user", content: pending } as AiMessageT} />
              <div className="flex items-center gap-2 text-sm text-muted"><Spinner className="h-4 w-4" /> A consultar os dados e a preparar a resposta…</div>
            </>
          )}
          <div ref={end} />
        </div>
        <form
          className="flex items-end gap-2 border-t p-3"
          onSubmit={(e) => {
            e.preventDefault();
            send(question);
          }}
        >
          <Textarea
            rows={2}
            value={question}
            maxLength={2000}
            placeholder={ready ? "Ex.: Que oportunidades estão em risco?" : "IA indisponível"}
            disabled={!ready}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(question);
              }
            }}
          />
          <Button type="submit" disabled={!ready || question.trim().length < 2 || ask.isPending}>
            <Send className="h-4 w-4" /> Enviar
          </Button>
        </form>
      </Card>
    </div>
  );
}

function MessageBubble({ m }: { m: AiMessageT }) {
  const [open, setOpen] = useState(false);
  if (m.role === "tool") {
    const d = m.data as ToolResult;
    return (
      <div className="ml-9 rounded-lg border border-dashed px-3 py-2">
        <button className="flex w-full items-center gap-2 text-left text-xs text-muted" onClick={() => setOpen((o) => !o)}>
          <Database className="h-3.5 w-3.5" />
          Consulta «{m.tool_name}»{m.error ? ` · erro: ${m.error}` : d?.title ? ` · ${d.title}` : ""}
          <span className="ml-auto">{open ? "Esconder dados" : "Ver dados"}</span>
        </button>
        {open && d && "columns" in d && <div className="mt-2"><ToolResultView data={d} compact /></div>}
      </div>
    );
  }
  const user = m.role === "user";
  return (
    <div className={`flex gap-2 ${user ? "flex-row-reverse" : ""}`}>
      <div className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${user ? "bg-black/5 dark:bg-white/10" : "bg-[var(--color-brand)] text-white"}`}>
        {user ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
      </div>
      <div className={`max-w-[80%] rounded-xl px-3 py-2 text-sm ${user ? "bg-black/5 dark:bg-white/10" : "border"}`}>
        <div className="whitespace-pre-wrap">{m.content}</div>
        {m.error && <p className="mt-1 text-xs text-red-600">{m.error}</p>}
        {!user && m.model && (
          <p className="mt-1 text-[11px] text-muted">
            Gerado por IA · {m.model}
            {m.duration_ms ? ` · ${(m.duration_ms / 1000).toFixed(1)} s` : ""} · confirme os números nas tabelas de dados
          </p>
        )}
      </div>
    </div>
  );
}

function DirectTools() {
  const tools = useTools();
  const [name, setName] = useState<string>("resumo_comercial");
  const [args, setArgs] = useState<Record<string, unknown>>({});
  const tool = tools.data?.tools.find((t) => t.name === name);
  const run = useMutation({
    mutationFn: () => api<ToolResult>(`/ai/tools/${name}`, { method: "POST", body: { args } }),
    onError: (e) => toast.error(errMsg(e)),
  });
  useEffect(() => {
    setArgs({});
    run.reset();
  }, [name]); // eslint-disable-line react-hooks/exhaustive-deps
  if (tools.isLoading) return <Spinner />;
  const props = Object.entries(tool?.parameters.properties ?? {});
  const required = tool?.parameters.required ?? [];
  const missing = required.some((k) => !String(args[k] ?? "").trim());
  return (
    <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
      <Card className="h-fit space-y-3 p-4">
        <p className="text-xs text-muted">As mesmas consultas que o assistente usa, executadas diretamente sobre os dados do CRM. Não precisam do modelo de IA.</p>
        <Field label="Consulta">
          <Select value={name} onChange={(e) => setName(e.target.value)}>
            {tools.data?.tools.map((t) => <option key={t.name} value={t.name}>{t.label}</option>)}
          </Select>
        </Field>
        {tool && <p className="text-xs text-muted">{tool.description}</p>}
        {props.map(([k, p]) => (
          <Field key={k} label={ARG_LABELS[k] ?? k}>
            {p.enum ? (
              <Select value={String(args[k] ?? p.default ?? "")} onChange={(e) => setArgs((a) => ({ ...a, [k]: e.target.value }))}>
                {p.enum.map((v) => <option key={v} value={v}>{ENUM_LABELS[v] ?? v}</option>)}
              </Select>
            ) : p.type === "integer" ? (
              <Input
                type="number"
                value={String(args[k] ?? p.default ?? "")}
                onChange={(e) => setArgs((a) => ({ ...a, [k]: e.target.value === "" ? undefined : Number(e.target.value) }))}
              />
            ) : (
              <Input value={String(args[k] ?? "")} onChange={(e) => setArgs((a) => ({ ...a, [k]: e.target.value }))} />
            )}
          </Field>
        ))}
        <Button className="w-full" onClick={() => run.mutate()} disabled={run.isPending || missing}>
          {run.isPending ? <Spinner className="h-4 w-4" /> : <Play className="h-4 w-4" />} Executar
        </Button>
      </Card>
      <Card className="p-4">
        {run.data ? (
          <ToolResultView data={run.data} />
        ) : (
          <Empty title="Escolha uma consulta e clique em Executar" icon={<Database className="h-8 w-8" />} />
        )}
      </Card>
    </div>
  );
}

function AiSettingsPanel() {
  const status = useAiStatus();
  const qc = useQueryClient();
  const [enabled, setEnabled] = useState(true);
  const [external, setExternal] = useState(false);
  useEffect(() => {
    if (status.data?.tenant) {
      setEnabled(status.data.tenant.enabled);
      setExternal(status.data.tenant.allow_external);
    }
  }, [status.data]);
  const save = useMutation({
    mutationFn: () => api("/ai/settings", { method: "PUT", body: { enabled, allow_external: external } }),
    onSuccess: () => {
      toast.success("Configuração da IA guardada.");
      qc.invalidateQueries({ queryKey: ["ai-status"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const s = status.data;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card className="space-y-3 p-4">
        <h3 className="flex items-center gap-2 font-semibold"><Settings2 className="h-4 w-4" /> Esta empresa</h3>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          <span>Permitir o uso de IA com os dados desta empresa (assistente, resumos, sugestões, insights e base de conhecimento).</span>
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={external} onChange={(e) => setExternal(e.target.checked)} />
          <span>
            Autorizar o envio de dados a um fornecedor de IA externo (só se o servidor estiver configurado com um).
            Por omissão a IA corre localmente e nenhum dado sai do servidor.
          </span>
        </label>
        <Button onClick={() => save.mutate()} disabled={save.isPending}>Guardar</Button>
      </Card>
      <Card className="space-y-2 p-4 text-sm">
        <h3 className="flex items-center gap-2 font-semibold"><Bot className="h-4 w-4" /> Servidor de IA</h3>
        {!s ? (
          <Spinner />
        ) : (
          <dl className="grid grid-cols-[10rem_1fr] gap-y-1">
            <dt className="text-muted">Fornecedor</dt>
            <dd>{s.external ? "Externo (compatível com OpenAI)" : "Ollama (local)"}</dd>
            <dt className="text-muted">Modelo de conversa</dt>
            <dd>{s.chat_model} {s.chat_ready ? <Badge className="bg-emerald-500/15 text-emerald-700">instalado</Badge> : <Badge className="bg-amber-500/15 text-amber-700">em falta</Badge>}</dd>
            <dt className="text-muted">Modelo de pesquisa</dt>
            <dd>{s.embed_model} {s.embed_ready ? <Badge className="bg-emerald-500/15 text-emerald-700">instalado</Badge> : <Badge className="bg-amber-500/15 text-amber-700">em falta</Badge>}</dd>
            <dt className="text-muted">Base vetorial (Qdrant)</dt>
            <dd>{s.vector_store ? "Disponível" : "Indisponível"}</dd>
            {s.error && (<><dt className="text-muted">Detalhe</dt><dd className="text-amber-700 dark:text-amber-300">{s.error}</dd></>)}
          </dl>
        )}
        <p className="text-xs text-muted">Os modelos são definidos no ficheiro .env do servidor (AI_CHAT_MODEL e AI_EMBED_MODEL). Ver docs/ia.md.</p>
      </Card>
    </div>
  );
}
