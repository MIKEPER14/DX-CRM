import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Copy, KeyRound, Pencil, Plus, Power, RefreshCw } from "lucide-react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Tabs } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useFacets, usePipelines } from "@/lib/hooks";
import type { AgentAction, AgentConversation, AgentKey } from "@/lib/types";
import { useSession } from "@/state/session";
import LeadsPage from "./Leads";
import { copyText } from "./Forms";

type TabKey = "leads" | "chaves" | "conversas" | "acoes" | "api";

const ACTION_STATUS: Record<AgentAction["status"], { label: string; cls: string }> = {
  ok: { label: "OK", cls: "bg-emerald-500/15 text-emerald-700" },
  denied: { label: "Recusada", cls: "bg-amber-500/15 text-amber-700" },
  error: { label: "Erro", cls: "bg-red-500/15 text-red-700" },
};

const ENDPOINTS: { method: string; path: string; scope: string; desc: string }[] = [
  { method: "GET", path: "/me", scope: "—", desc: "Identifica a chave, a empresa e as permissões." },
  { method: "GET", path: "/pipelines", scope: "—", desc: "Funis e fases (só as fases abertas podem ser usadas em /move)." },
  { method: "GET", path: "/contacts/lookup?email=|phone=", scope: "contacts:read", desc: "Procura um contacto; devolve agent_paused." },
  { method: "GET", path: "/conversations/{conversation_id}", scope: "—", desc: "Diz se a conversa foi assumida por um comercial (paused)." },
  { method: "POST", path: "/leads", scope: "leads:create", desc: "Cria uma lead (mesmo formato do webhook: name, email, phone, message, utm_*, conversation_id, qualificação…)." },
  { method: "PATCH", path: "/contacts/{id}", scope: "contacts:update", desc: "Atualiza nome, email, telefone, empresa, website, localização…" },
  { method: "POST", path: "/opportunities/{id}/qualify", scope: "opportunities:qualify", desc: "{ qualification: {…}, lead_score? }" },
  { method: "POST", path: "/opportunities/{id}/score", scope: "score:update", desc: "{ lead_score: 0-100, reason? }" },
  { method: "POST", path: "/opportunities/{id}/notes", scope: "notes:create", desc: "{ text }" },
  { method: "POST", path: "/opportunities/{id}/move", scope: "opportunities:move", desc: "{ stage_id | stage_name, reason? } — só fases abertas; bloqueado se a conversa foi assumida." },
  { method: "POST", path: "/meeting-requests", scope: "meetings:request", desc: "{ opportunity_id, preferred_times[], notes? } — cria uma tarefa para o comercial confirmar; não marca a reunião." },
  { method: "POST", path: "/tasks", scope: "tasks:create", desc: "{ title, description?, due_at?, priority?, opportunity_id | contact_id }" },
  { method: "GET", path: "/knowledge/search?q=&limit=", scope: "knowledge:read", desc: "Pesquisa semântica na Base de Conhecimento da empresa da chave (módulo IA). Devolve excertos com título e relevância." },
  { method: "POST", path: "/opportunities/{id}/assign", scope: "contacts:assign", desc: "{ owner_id?, reason? } — sem owner_id usa a distribuição rotativa da chave; bloqueado se a conversa foi assumida." },
];

function KeyDialog({ open, onOpenChange, k, onToken }: { open: boolean; onOpenChange: (o: boolean) => void; k: AgentKey | null; onToken: (t: string) => void }) {
  const qc = useQueryClient();
  const { data: scopes } = useQuery({ queryKey: ["agent-scopes"], queryFn: () => api<{ key: string; label: string }[]>("/agents/scopes"), staleTime: Infinity });
  const { data: pipelines } = usePipelines();
  const { data: facets } = useFacets();
  const blank = { name: "", agent: "rafael", scopes: [] as string[], pipeline_id: "", stage_id: "", assign_owner_ids: [] as string[], is_active: true };
  const [f, setF] = useState(blank);
  useEffect(() => {
    if (!open) return;
    setF(k ? { name: k.name, agent: k.agent, scopes: k.scopes, pipeline_id: k.pipeline_id ?? "", stage_id: k.stage_id ?? "", assign_owner_ids: k.assign_owner_ids, is_active: k.is_active }
      : { ...blank, scopes: scopes?.map((s) => s.key) ?? [] });
  }, [open, k, scopes]); // eslint-disable-line react-hooks/exhaustive-deps
  const pipeline = pipelines?.find((p) => p.id === f.pipeline_id);
  const save = useMutation({
    mutationFn: () => {
      const body = { ...f, pipeline_id: f.pipeline_id || null, stage_id: f.stage_id || null };
      return k ? api<AgentKey>(`/agents/keys/${k.id}`, { method: "PUT", body }) : api<AgentKey>("/agents/keys", { method: "POST", body });
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["agent-keys"] });
      onOpenChange(false);
      if (r.token) onToken(r.token);
      else toast.success("Chave atualizada.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title={k ? "Editar chave de API" : "Nova chave de API"}
      description="Cada chave pertence a uma empresa e só pode fazer as ações autorizadas. O token é mostrado uma única vez."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button><Button loading={save.isPending} disabled={!f.name.trim()} onClick={() => save.mutate()}>Guardar</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nome"><Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: Rafael — WhatsApp" /></Field>
        <Field label="Identificador do agente" hint="minúsculas, ex.: rafael"><Input value={f.agent} onChange={(e) => setF({ ...f, agent: e.target.value.toLowerCase() })} /></Field>
        <Field label="Funil para novas leads" hint="Vazio = funil por omissão.">
          <Select value={f.pipeline_id} onChange={(e) => setF({ ...f, pipeline_id: e.target.value, stage_id: "" })}>
            <option value="">Funil por omissão</option>
            {pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Coluna de entrada">
          <Select value={f.stage_id} onChange={(e) => setF({ ...f, stage_id: e.target.value })} disabled={!pipeline}>
            <option value="">Primeira coluna</option>
            {pipeline?.stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <div className="sm:col-span-2">
          <div className="mb-1.5 text-xs font-medium text-muted">Permissões</div>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {scopes?.map((s) => (
              <label key={s.key} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.scopes.includes(s.key)} onChange={() => setF({ ...f, scopes: toggle(f.scopes, s.key) })} />
                {s.label} <code className="text-xs text-muted">{s.key}</code>
              </label>
            ))}
          </div>
        </div>
        <div className="sm:col-span-2">
          <div className="mb-1.5 text-xs font-medium text-muted">Distribuição rotativa por comerciais (encaminhamento)</div>
          <div className="flex flex-wrap gap-2">
            {facets?.owners.length ? facets.owners.map((o) => (
              <label key={o.id} className="flex items-center gap-1.5 rounded-lg border px-2 py-1 text-sm">
                <input type="checkbox" className="accent-[#FF6600]" checked={f.assign_owner_ids.includes(o.id)} onChange={() => setF({ ...f, assign_owner_ids: toggle(f.assign_owner_ids, o.id) })} />
                {o.name}
              </label>
            )) : <span className="text-sm text-muted">Sem comerciais nesta empresa.</span>}
          </div>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Chave ativa
        </label>
      </div>
    </Dialog>
  );
}

function TokenDialog({ token, onClose }: { token: string | null; onClose: () => void }) {
  return (
    <Dialog open={!!token} onOpenChange={(o) => !o && onClose()} title="Token da chave de API"
      description="Copie agora: por segurança o token não volta a ser mostrado. Guarde-o na configuração do Rafael (variável de ambiente), nunca no código."
      footer={<Button onClick={onClose}>Já guardei o token</Button>}>
      <div className="flex items-center gap-2">
        <code className="flex-1 break-all rounded-lg surface-2 p-2 text-xs">{token}</code>
        <Button size="icon" variant="ghost" onClick={() => token && copyText(token)} aria-label="Copiar token"><Copy className="h-4 w-4" /></Button>
      </div>
    </Dialog>
  );
}

function KeysTab() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const [dlg, setDlg] = useState<{ open: boolean; k: AgentKey | null }>({ open: false, k: null });
  const [token, setToken] = useState<string | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ["agent-keys", tenantId], queryFn: () => api<AgentKey[]>("/agents/keys") });
  const { data: pipelines } = usePipelines();
  const rotate = useMutation({
    mutationFn: (k: AgentKey) => api<AgentKey>(`/agents/keys/${k.id}/rotate`, { method: "POST" }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["agent-keys"] }); if (r.token) setToken(r.token); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const toggle = useMutation({
    mutationFn: (k: AgentKey) => api(`/agents/keys/${k.id}`, { method: "PUT", body: { name: k.name, agent: k.agent, scopes: k.scopes, pipeline_id: k.pipeline_id, stage_id: k.stage_id, assign_owner_ids: k.assign_owner_ids, is_active: !k.is_active } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["agent-keys"] }),
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (!tenantId) return <Card><Empty title="Escolha uma empresa no seletor do topo" icon={<KeyRound className="h-8 w-8" />}>As chaves de API são criadas por empresa.</Empty></Card>;
  return (
    <div className="space-y-3">
      <div className="flex justify-end"><Button onClick={() => setDlg({ open: true, k: null })}><Plus className="h-4 w-4" /> Nova chave</Button></div>
      {isLoading ? <Spinner /> : !data?.length ? (
        <Card><Empty title="Sem chaves de API" icon={<KeyRound className="h-8 w-8" />}>Crie uma chave para o Rafael aceder à API do DX-CRM.</Empty></Card>
      ) : data.map((k) => (
        <Card key={k.id} className="p-4">
          <div className="flex flex-wrap items-center gap-2">
            <KeyRound className="h-4 w-4 text-brand" />
            <b>{k.name}</b>
            <code className="text-xs text-muted">{k.key_prefix}</code>
            <Badge>{k.agent}</Badge>
            {k.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
            <Badge className={k.is_active ? "bg-emerald-500/15 text-emerald-700" : ""}>{k.is_active ? "Ativa" : "Inativa"}</Badge>
            <div className="ml-auto flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => setDlg({ open: true, k })}><Pencil className="h-4 w-4" /> Editar</Button>
              <Button size="sm" variant="ghost" loading={rotate.isPending && rotate.variables?.id === k.id}
                onClick={() => window.confirm("Gerar um token novo? O token atual deixa de funcionar imediatamente.") && rotate.mutate(k)}><RefreshCw className="h-4 w-4" /> Rodar token</Button>
              <Button size="sm" variant="ghost" loading={toggle.isPending && toggle.variables?.id === k.id} onClick={() => toggle.mutate(k)}><Power className="h-4 w-4" /> {k.is_active ? "Desativar" : "Ativar"}</Button>
            </div>
          </div>
          <div className="mt-2 text-sm text-muted">
            {k.scopes.length} permissões: {k.scopes.join(", ") || "nenhuma"}
            <div>Entrada: {pipelines?.find((p) => p.id === k.pipeline_id)?.name ?? "funil por omissão"} · {k.assign_owner_ids.length} comerciais na rotação · último uso: {k.last_used_at ? fmtDateTime(k.last_used_at) : "nunca"}</div>
          </div>
        </Card>
      ))}
      <KeyDialog open={dlg.open} onOpenChange={(o) => setDlg({ ...dlg, open: o })} k={dlg.k} onToken={setToken} />
      <TokenDialog token={token} onClose={() => setToken(null)} />
    </div>
  );
}

function ConversationsTab() {
  const { tenantId } = useSession();
  const [paused, setPaused] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["agent-conversations", tenantId, paused],
    queryFn: () => api<AgentConversation[]>("/agents/conversations", { query: { paused: paused || undefined } }),
  });
  return (
    <Card className="p-0">
      <div className="flex items-center gap-2 border-b p-3">
        <span className="text-sm text-muted">Conversas que o agente comunicou ao CRM. Um comercial pode assumir a conversa na ficha do contacto (separador Inteligência Artificial).</span>
        <Select className="ml-auto h-9 w-56" value={paused} onChange={(e) => setPaused(e.target.value)} aria-label="Estado">
          <option value="">Todas</option>
          <option value="true">Assumidas (em pausa)</option>
          <option value="false">Com o agente</option>
        </Select>
      </div>
      {isLoading ? <Spinner /> : !data?.length ? <Empty title="Sem conversas" /> : (
        <table className="w-full text-sm">
          <thead className="surface-2 text-left text-xs text-muted">
            <tr><th className="px-3 py-2">Contacto</th><th className="px-3 py-2">Agente</th><th className="px-3 py-2">Conversa</th><th className="px-3 py-2">Estado</th><th className="px-3 py-2">Atualizada</th></tr>
          </thead>
          <tbody>
            {data.map((c) => (
              <tr key={c.id} className="border-t">
                <td className="px-3 py-2">{c.contact_id ? <Link className="hover:text-brand" to={`/contactos?ficha=${c.contact_id}`}>{c.contact_name ?? "—"}</Link> : "—"}</td>
                <td className="px-3 py-2">{c.agent}</td>
                <td className="max-w-[14rem] truncate px-3 py-2 font-mono text-xs">{c.conversation_id}</td>
                <td className="px-3 py-2">
                  {c.paused ? <Badge className="bg-amber-500/15 text-amber-700">Assumida{c.paused_by_name ? ` por ${c.paused_by_name}` : ""}</Badge> : <Badge className="bg-emerald-500/15 text-emerald-700">Agente</Badge>}
                </td>
                <td className="whitespace-nowrap px-3 py-2">{fmtDateTime(c.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function ActionsTab() {
  const { tenantId } = useSession();
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const { data, isLoading } = useQuery({
    queryKey: ["agent-actions", tenantId, status],
    queryFn: () => api<AgentAction[]>("/agents/actions", { query: { status: status || undefined, limit: 200 } }),
  });
  return (
    <Card className="p-0">
      <div className="flex items-center gap-2 border-b p-3">
        <span className="text-sm text-muted">Todas as ações pedidas pelos agentes, incluindo as recusadas por falta de permissão.</span>
        <Select className="ml-auto h-9 w-52" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
          <option value="">Todos os estados</option>
          {Object.entries(ACTION_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
      </div>
      {isLoading ? <Spinner /> : !data?.length ? <Empty title="Sem ações registadas" /> : (
        <ul className="divide-y">
          {data.map((a) => (
            <li key={a.id} className="px-3 py-2 text-sm">
              <button className="flex w-full flex-wrap items-center gap-2 text-left" onClick={() => setOpen(open === a.id ? null : a.id)}>
                <span className="whitespace-nowrap text-muted">{fmtDateTime(a.created_at)}</span>
                <code className="text-xs">{a.action}</code>
                <span className="text-muted">{a.agent}{a.key_name ? ` · ${a.key_name}` : ""}</span>
                {a.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
                <Badge className={`ml-auto ${ACTION_STATUS[a.status]?.cls ?? ""}`}>{ACTION_STATUS[a.status]?.label ?? a.status}</Badge>
              </button>
              {a.error && <div className="mt-1 text-xs text-red-600">{a.error}</div>}
              {open === a.id && (
                <div className="mt-2 grid gap-2 md:grid-cols-2">
                  <pre className="max-h-56 overflow-auto rounded-lg surface-2 p-2 text-xs">{JSON.stringify(a.request, null, 2)}</pre>
                  <pre className="max-h-56 overflow-auto rounded-lg surface-2 p-2 text-xs">{JSON.stringify(a.result, null, 2)}</pre>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ApiTab() {
  const base = `${window.location.origin}/api/v1/agent`;
  return (
    <Card className="p-4 text-sm">
      <p className="text-muted">
        Base: <code>{base}</code> · Autenticação: <code>Authorization: Bearer dxa_…</code>. Todas as respostas são JSON e todas as ações ficam no registo.
        Quando um comercial assume a conversa, as respostas indicam <code>agent_paused: true</code>: o Rafael deve parar as respostas automáticas;
        mover e encaminhar são recusados (409) até o agente ser retomado.
      </p>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="surface-2 text-left text-xs text-muted"><tr><th className="px-3 py-2">Método</th><th className="px-3 py-2">Caminho</th><th className="px-3 py-2">Permissão</th><th className="px-3 py-2">Descrição</th></tr></thead>
          <tbody>
            {ENDPOINTS.map((e) => (
              <tr key={e.method + e.path} className="border-t align-top">
                <td className="px-3 py-2 font-mono text-xs">{e.method}</td>
                <td className="px-3 py-2 font-mono text-xs">{e.path}</td>
                <td className="px-3 py-2 font-mono text-xs">{e.scope}</td>
                <td className="px-3 py-2">{e.desc}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-muted">Documentação completa em docs/integracoes.md. O webhook do tipo «Rafael IA» (página Webhooks) continua disponível para envio simples de leads.</p>
    </Card>
  );
}

export default function RafaelPage() {
  const { isAdmin } = useSession();
  const [tab, setTab] = useState<TabKey>("leads");
  const tabs: { key: TabKey; label: string }[] = [
    { key: "leads", label: "Leads do Rafael" },
    ...(isAdmin ? ([
      { key: "chaves", label: "Chaves de API" },
      { key: "conversas", label: "Conversas" },
      { key: "acoes", label: "Registo de ações" },
      { key: "api", label: "Referência da API" },
    ] as const) : []),
  ];
  return (
    <div className="space-y-4">
      <PageHeader title="Rafael IA" subtitle="O Rafael é um projeto independente: liga-se ao DX-CRM apenas pela API e por webhooks, sem acesso à base de dados." />
      <Card className="flex items-start gap-3 p-4 text-sm">
        <div className="rounded-xl bg-brand/10 p-2.5 text-brand"><Bot className="h-5 w-5" /></div>
        <p className="text-muted">
          Com uma chave de API, o Rafael pode criar leads, atualizar contactos, qualificar, pontuar, adicionar notas, mover oportunidades (só fases abertas),
          pedir reuniões, criar tarefas e encaminhar para comerciais — apenas o que a chave permitir. Os comerciais podem assumir uma conversa a qualquer momento na ficha do contacto.
        </p>
      </Card>
      <Tabs<TabKey> value={tab} onChange={setTab} tabs={tabs} />
      {tab === "leads" && <LeadsPage agent="rafael" title="Leads do Rafael" subtitle="Entradas recebidas através do agente Rafael." />}
      {tab === "chaves" && <KeysTab />}
      {tab === "conversas" && <ConversationsTab />}
      {tab === "acoes" && <ActionsTab />}
      {tab === "api" && <ApiTab />}
    </div>
  );
}
