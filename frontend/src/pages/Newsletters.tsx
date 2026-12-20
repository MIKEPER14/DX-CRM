import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Download, Mail, Plug, RefreshCw, Send, ShieldCheck, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Tabs } from "@/components/ui";
import { api, apiDownload, ApiError, apiUpload } from "@/lib/api";
import { fmtDate, fmtDateTime, fmtEUR, fmtNum, fmtPct } from "@/lib/format";
import { useSession } from "@/state/session";

interface ProviderField { key: string; label: string; secret: boolean; required: boolean }
interface Provider { key: "brevo" | "mailchimp" | "klaviyo"; name: string; fields: ProviderField[]; docs: string }
interface Conn {
  id: string; provider: Provider["key"]; provider_name: string; name: string; config: Record<string, string>;
  secrets_set: string[]; mode: "test" | "live"; status: "pending" | "ok" | "error"; last_error: string | null;
  last_sync_at: string | null; missing: string[]; is_demo: boolean;
}
interface Campaign {
  id: string; connection_id: string; provider: string | null; name: string; subject: string | null; sent_at: string | null;
  recipients: number | null; delivered: number | null; opens_unique: number | null; clicks_unique: number | null;
  unsubscribes: number | null; bounces: number | null; open_rate: number | null; click_rate: number | null;
  conversions: number | null; revenue: number | null; is_demo: boolean;
}
interface Totals {
  campaigns: number; recipients: number | null; delivered: number | null; opens_unique: number | null; clicks_unique: number | null;
  unsubscribes: number | null; bounces: number | null; conversions: number | null; revenue: number | null;
  open_rate: number | null; click_rate: number | null;
}
interface NList { id: string; connection_id: string; external_id: string; name: string; member_count: number | null; is_demo: boolean }
interface Push {
  id: string; connection_id: string; list_name: string | null; mode: string; status: string; eligible: number; sent: number;
  skipped_no_consent: number; skipped_excluded: number; errors: number; details: Record<string, unknown>; created_at: string;
}
interface Exclusion { id: string; email: string; reason: string | null; source: string; is_demo: boolean; created_at: string }

const rate = (v: number | null | undefined) => (v === null || v === undefined ? "—" : fmtPct(v * 100));
const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const STATUS: Record<Conn["status"], { label: string; cls: string }> = {
  pending: { label: "Por testar", cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300" },
  ok: { label: "Ligada", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" },
  error: { label: "Erro", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
};
const PUSH_STATUS: Record<string, string> = { simulated: "Simulado (modo de teste)", done: "Concluído", partial: "Parcial", error: "Erro" };
const SOURCE: Record<string, string> = { manual: "Manual", csv: "Ficheiro", crm: "CRM", plataforma: "Plataforma" };

type Tab = "campanhas" | "listas" | "exclusoes" | "ligacoes";

export default function NewslettersPage() {
  const { isAdmin } = useSession();
  const [tab, setTab] = useState<Tab>("campanhas");
  const tabs: { key: Tab; label: string }[] = [
    { key: "campanhas", label: "Campanhas" },
    { key: "listas", label: "Listas e envio de contactos" },
    { key: "exclusoes", label: "Exclusões" },
    ...(isAdmin ? [{ key: "ligacoes" as Tab, label: "Ligações" }] : []),
  ];
  return (
    <div className="space-y-4">
      <PageHeader
        title="Newsletters"
        subtitle="Estatísticas das campanhas lidas diretamente da Brevo, Mailchimp e Klaviyo. O CRM nunca cria nem envia campanhas."
      />
      <RequireTenant>
        <Tabs<Tab> tabs={tabs} value={tab} onChange={setTab} />
        <div className="pt-2">
          {tab === "campanhas" && <Campaigns onConnect={() => setTab("ligacoes")} />}
          {tab === "listas" && <ListsAndPush />}
          {tab === "exclusoes" && <Exclusions />}
          {tab === "ligacoes" && isAdmin && <Connections />}
        </div>
      </RequireTenant>
    </div>
  );
}

function useConnections() {
  const { tenantId } = useSession();
  return useQuery({ queryKey: ["nl-connections", tenantId], queryFn: () => api<Conn[]>("/newsletters/connections") });
}

// ---------------------------------------------------------------- campanhas

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="p-3">
      <div className="text-xs text-muted">{label}</div>
      <div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="text-[11px] text-muted">{hint}</div>}
    </Card>
  );
}

function Campaigns({ onConnect }: { onConnect: () => void }) {
  const { tenantId, isAdmin } = useSession();
  const { data: conns } = useConnections();
  const [conn, setConn] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["nl-campaigns", tenantId, conn],
    queryFn: () => api<{ items: Campaign[]; totals: Totals; has_demo: boolean }>("/newsletters/campaigns", { query: { connection_id: conn || undefined } }),
  });
  if (isLoading || !data) return <Spinner />;
  const t = data.totals;
  if (!data.items.length) {
    return (
      <Card>
        <Empty title="Sem campanhas sincronizadas" icon={<Mail className="h-8 w-8" />}>
          {conns?.length ? "Sincronize uma ligação para importar as estatísticas das campanhas enviadas." : "Ligue a conta Brevo, Mailchimp ou Klaviyo desta empresa para ver as estatísticas."}
          {isAdmin && <div className="mt-3"><Button size="sm" onClick={onConnect}><Plug className="h-4 w-4" /> Gerir ligações</Button></div>}
        </Empty>
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      {data.has_demo && (
        <div className="rounded-lg border border-brand/40 bg-brand/5 px-3 py-2 text-sm">
          <strong>DEMONSTRAÇÃO:</strong> as campanhas marcadas como demo são fictícias e não vêm de nenhuma plataforma.
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Select className="h-9 w-64" value={conn} onChange={(e) => setConn(e.target.value)}>
          <option value="">Todas as ligações</option>
          {conns?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </Select>
        <span className="text-xs text-muted">Taxas calculadas sobre emails entregues, a partir dos valores devolvidos pela plataforma.</span>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Kpi label="Campanhas" value={fmtNum(t.campaigns)} />
        <Kpi label="Entregues" value={fmtNum(t.delivered)} hint={`de ${fmtNum(t.recipients)} enviados`} />
        <Kpi label="Taxa de abertura" value={rate(t.open_rate)} hint={`${fmtNum(t.opens_unique)} aberturas únicas`} />
        <Kpi label="Taxa de cliques" value={rate(t.click_rate)} hint={`${fmtNum(t.clicks_unique)} cliques únicos`} />
        <Kpi label="Descadastros" value={fmtNum(t.unsubscribes)} />
        <Kpi label="Devoluções" value={fmtNum(t.bounces)} />
        <Kpi label="Conversões" value={fmtNum(t.conversions)} hint="Quando a plataforma as fornece" />
        <Kpi label="Receita atribuída" value={t.revenue === null ? "—" : fmtEUR(t.revenue)} hint="Quando a plataforma a fornece" />
      </div>
      <Card className="overflow-x-auto p-0">
        <table className="w-full text-sm">
          <thead className="surface-2 text-left text-xs text-muted">
            <tr>
              <th className="px-3 py-2">Campanha</th><th className="px-3 py-2">Enviada</th><th className="px-3 py-2 text-right">Entregues</th>
              <th className="px-3 py-2 text-right">Abertura</th><th className="px-3 py-2 text-right">Cliques</th>
              <th className="px-3 py-2 text-right">Descadastros</th><th className="px-3 py-2 text-right">Devoluções</th>
              <th className="px-3 py-2 text-right">Conversões</th><th className="px-3 py-2 text-right">Receita</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((c) => (
              <tr key={c.id} className="border-t">
                <td className="px-3 py-2">
                  <div className="font-medium">{c.name} {c.is_demo && <Badge className="ml-1 bg-brand/15">DEMO</Badge>}</div>
                  <div className="text-xs text-muted">{c.subject ?? "—"} · {c.provider ? c.provider[0].toUpperCase() + c.provider.slice(1) : ""}</div>
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-xs">{fmtDate(c.sent_at)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{fmtNum(c.delivered)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{rate(c.open_rate)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{rate(c.click_rate)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{fmtNum(c.unsubscribes)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{fmtNum(c.bounces)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{fmtNum(c.conversions)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{c.revenue === null ? "—" : fmtEUR(c.revenue)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- listas e envio

function ListsAndPush() {
  const { tenantId, isAdmin } = useSession();
  const qc = useQueryClient();
  const { data: conns } = useConnections();
  const [connId, setConnId] = useState("");
  const conn = conns?.find((c) => c.id === connId) ?? conns?.[0];
  useEffect(() => { if (!connId && conns?.length) setConnId(conns[0].id); }, [conns, connId]);
  const { data: lists } = useQuery({
    queryKey: ["nl-lists", tenantId, conn?.id], enabled: !!conn,
    queryFn: () => api<NList[]>("/newsletters/lists", { query: { connection_id: conn!.id } }),
  });
  const [tag, setTag] = useState("");
  const { data: aud } = useQuery({
    queryKey: ["nl-audience", tenantId, tag],
    queryFn: () => api<{ eligible: number; skipped_no_consent: number; skipped_excluded: number; sample: { id: string; name: string; email: string }[] }>("/newsletters/audience", { query: { tag: tag || undefined } }),
  });
  const { data: pushes } = useQuery({ queryKey: ["nl-pushes", tenantId], queryFn: () => api<Push[]>("/newsletters/pushes") });
  const [listId, setListId] = useState("");
  const [confirm, setConfirm] = useState(false);
  const push = useMutation({
    mutationFn: () => api<Push>("/newsletters/push", { method: "POST", body: { connection_id: conn!.id, list_id: listId, tag: tag || null, confirm: true } }),
    onSuccess: (p) => {
      setConfirm(false);
      toast.success(p.status === "simulated" ? `Simulação: ${p.eligible} contactos seriam enviados (modo de teste).` : `${p.sent} contactos enviados para a lista.`);
      qc.invalidateQueries({ queryKey: ["nl-pushes"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  if (!conns) return <Spinner />;
  if (!conns.length) return <Card><Empty title="Sem ligações de newsletter" icon={<Plug className="h-8 w-8" />}>Um administrador tem de ligar primeiro a conta da plataforma.</Empty></Card>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-4">
        <div className="mb-3 flex items-center gap-2">
          <h3 className="flex-1 font-semibold">Listas na plataforma</h3>
          <Select className="h-9 w-56" value={conn?.id ?? ""} onChange={(e) => { setConnId(e.target.value); setListId(""); }}>
            {conns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </div>
        {!lists?.length ? (
          <p className="text-sm text-muted">Sem listas. Sincronize a ligação no separador «Ligações».</p>
        ) : (
          <ul className="divide-y text-sm">
            {lists.map((l) => (
              <li key={l.id} className="flex items-center justify-between py-2">
                <span>{l.name} {l.is_demo && <Badge className="ml-1 bg-brand/15">DEMO</Badge>}</span>
                <span className="text-xs text-muted">{l.member_count === null ? "—" : `${fmtNum(l.member_count)} contactos`}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card className="p-4">
        <h3 className="font-semibold">Enviar contactos para uma lista</h3>
        <p className="mt-1 text-xs text-muted">
          Só são enviados contactos com email e <strong>consentimento de marketing explícito</strong>, excluindo a lista de exclusões. Em modo de teste nada sai do CRM.
        </p>
        <div className="mt-3 grid grid-cols-3 gap-2 text-center">
          <div className="rounded-lg border p-2"><div className="text-lg font-semibold">{fmtNum(aud?.eligible)}</div><div className="text-[11px] text-muted">Elegíveis</div></div>
          <div className="rounded-lg border p-2"><div className="text-lg font-semibold">{fmtNum(aud?.skipped_no_consent)}</div><div className="text-[11px] text-muted">Sem consentimento</div></div>
          <div className="rounded-lg border p-2"><div className="text-lg font-semibold">{fmtNum(aud?.skipped_excluded)}</div><div className="text-[11px] text-muted">Excluídos</div></div>
        </div>
        {isAdmin && conn && (
          <div className="mt-3 space-y-2">
            <Field label="Filtrar por etiqueta (opcional)"><Input value={tag} onChange={(e) => setTag(e.target.value)} placeholder="ex.: cliente" /></Field>
            <Field label="Lista de destino">
              <Select value={listId} onChange={(e) => setListId(e.target.value)}>
                <option value="">Escolha a lista…</option>
                {lists?.map((l) => <option key={l.id} value={l.external_id}>{l.name}</option>)}
              </Select>
            </Field>
            <div className="flex items-center gap-2">
              <Badge className={conn.mode === "live" ? "bg-red-500/15 text-red-700" : "bg-amber-500/15 text-amber-700"}>
                {conn.mode === "live" ? "Modo de produção" : "Modo de teste"}
              </Badge>
              <Button className="ml-auto" disabled={!listId || !aud?.eligible} onClick={() => setConfirm(true)}>
                <Send className="h-4 w-4" /> {conn.mode === "live" ? "Enviar contactos" : "Simular envio"}
              </Button>
            </div>
          </div>
        )}
      </Card>
      <Card className="overflow-x-auto p-0 lg:col-span-2">
        <h3 className="p-3 font-semibold">Histórico de envios</h3>
        {!pushes?.length ? <p className="px-3 pb-3 text-sm text-muted">Ainda não houve envios.</p> : (
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Lista</th><th className="px-3 py-2">Estado</th><th className="px-3 py-2 text-right">Elegíveis</th><th className="px-3 py-2 text-right">Enviados</th><th className="px-3 py-2 text-right">Erros</th></tr>
            </thead>
            <tbody>
              {pushes.map((p) => (
                <tr key={p.id} className="border-t">
                  <td className="px-3 py-2 text-xs">{fmtDateTime(p.created_at)}</td>
                  <td className="px-3 py-2">{p.list_name ?? "—"}</td>
                  <td className="px-3 py-2">{PUSH_STATUS[p.status] ?? p.status}</td>
                  <td className="px-3 py-2 text-right">{fmtNum(p.eligible)}</td>
                  <td className="px-3 py-2 text-right">{fmtNum(p.sent)}</td>
                  <td className="px-3 py-2 text-right">{fmtNum(p.errors)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      <Dialog
        open={confirm}
        onOpenChange={setConfirm}
        title={conn?.mode === "live" ? "Confirmar envio de contactos" : "Simular envio"}
        footer={<><Button variant="ghost" onClick={() => setConfirm(false)}>Cancelar</Button><Button loading={push.isPending} onClick={() => push.mutate()}>{conn?.mode === "live" ? "Enviar" : "Simular"}</Button></>}
      >
        <p className="text-sm">
          {conn?.mode === "live"
            ? <>Vai adicionar <strong>{fmtNum(aud?.eligible)}</strong> contactos com consentimento à lista selecionada em <strong>{conn?.provider_name}</strong>. Contactos que se descadastraram na plataforma não são reativados.</>
            : <>Modo de teste: o CRM calcula quem seria enviado ({fmtNum(aud?.eligible)} contactos) mas não comunica com a plataforma.</>}
        </p>
      </Dialog>
    </div>
  );
}

// ---------------------------------------------------------------- exclusões

function Exclusions() {
  const { tenantId, isAdmin } = useSession();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["nl-exclusions", tenantId, search], queryFn: () => api<Exclusion[]>("/newsletters/exclusions", { query: { search: search || undefined } }) });
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["nl-exclusions"] }); qc.invalidateQueries({ queryKey: ["nl-audience"] }); };
  const add = useMutation({
    mutationFn: () => api("/newsletters/exclusions", { method: "POST", body: { email, reason: reason || null } }),
    onSuccess: () => { toast.success("Email adicionado às exclusões."); setEmail(""); setReason(""); refresh(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/newsletters/exclusions/${id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Exclusão removida."); refresh(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const importFile = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append("file", f); return apiUpload<{ added: number; invalid: number; total: number }>("/newsletters/exclusions/import", fd); },
    onSuccess: (r) => { toast.success(`${r.added} emails adicionados (${r.invalid} inválidos ignorados).`); refresh(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <div className="space-y-4">
      <Card className="p-4">
        <div className="flex items-start gap-2">
          <ShieldCheck className="mt-0.5 h-5 w-5 text-brand" />
          <p className="text-sm text-muted">
            Os emails desta lista nunca são enviados para as plataformas de newsletter, mesmo que o contacto tenha consentimento. Use-a para pedidos de remoção, endereços devolvidos ou concorrentes.
          </p>
        </div>
        {isAdmin && (
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <Field label="Email" className="min-w-56 flex-1"><Input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nome@empresa.pt" /></Field>
            <Field label="Motivo (opcional)" className="min-w-56 flex-1"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
            <Button loading={add.isPending} disabled={!email.includes("@")} onClick={() => add.mutate()}><Ban className="h-4 w-4" /> Excluir</Button>
            <input ref={fileRef} type="file" accept=".csv,.xlsx" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile.mutate(f); e.target.value = ""; }} />
            <Button variant="outline" loading={importFile.isPending} onClick={() => fileRef.current?.click()}><Upload className="h-4 w-4" /> Importar CSV/Excel</Button>
            <Button variant="outline" onClick={() => apiDownload("/newsletters/exclusions/export").catch((e) => toast.error(errMsg(e)))}><Download className="h-4 w-4" /> Exportar</Button>
          </div>
        )}
      </Card>
      <Card className="p-0">
        <div className="border-b p-3"><Input className="max-w-xs" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Pesquisar email…" /></div>
        {isLoading ? <Spinner /> : !data?.length ? <Empty title="Sem exclusões" /> : (
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted"><tr><th className="px-3 py-2">Email</th><th className="px-3 py-2">Motivo</th><th className="px-3 py-2">Origem</th><th className="px-3 py-2">Data</th><th /></tr></thead>
            <tbody>
              {data.map((x) => (
                <tr key={x.id} className="border-t">
                  <td className="px-3 py-2">{x.email} {x.is_demo && <Badge className="ml-1 bg-brand/15">DEMO</Badge>}</td>
                  <td className="px-3 py-2 text-muted">{x.reason ?? "—"}</td>
                  <td className="px-3 py-2">{SOURCE[x.source] ?? x.source}</td>
                  <td className="px-3 py-2 text-xs">{fmtDate(x.created_at)}</td>
                  <td className="px-3 py-2 text-right">{isAdmin && <Button size="icon" variant="ghost" title="Remover" onClick={() => remove.mutate(x.id)}><Trash2 className="h-4 w-4" /></Button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- ligações (administração)

function Connections() {
  const qc = useQueryClient();
  const { data: conns, isLoading } = useConnections();
  const { data: providers } = useQuery({ queryKey: ["nl-providers"], queryFn: () => api<Provider[]>("/newsletters/providers") });
  const [form, setForm] = useState<{ provider: Provider["key"]; values: Record<string, string> } | null>(null);
  const prov = useMemo(() => providers?.find((p) => p.key === form?.provider), [providers, form]);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["nl-connections"] }); qc.invalidateQueries({ queryKey: ["nl-campaigns"] }); qc.invalidateQueries({ queryKey: ["nl-lists"] }); qc.invalidateQueries({ queryKey: ["catalog"] }); };
  const create = useMutation({
    mutationFn: () => {
      const config: Record<string, string> = {}; const secrets: Record<string, string> = {};
      prov!.fields.forEach((f) => { const v = form!.values[f.key]?.trim(); if (v) (f.secret ? secrets : config)[f.key] = v; });
      return api<Conn>("/newsletters/connections", { method: "POST", body: { provider: form!.provider, config, secrets } });
    },
    onSuccess: () => { toast.success("Ligação criada em modo de teste. Teste e sincronize."); setForm(null); refresh(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  if (isLoading || !providers) return <Spinner />;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">
        {providers.map((p) => (
          <Card key={p.key} className="flex flex-col p-4">
            <h3 className="font-semibold">{p.name}</h3>
            <p className="mt-1 flex-1 text-sm text-muted">Chave de API da conta do cliente, guardada cifrada. Leitura de estatísticas e listas.</p>
            <div className="mt-3 flex items-center gap-2">
              <Button size="sm" onClick={() => setForm({ provider: p.key, values: {} })}><Plug className="h-4 w-4" /> Ligar {p.name}</Button>
              <a href={p.docs} target="_blank" rel="noreferrer" className="text-xs text-brand hover:underline">Onde obter a chave</a>
            </div>
          </Card>
        ))}
      </div>
      {conns?.map((c) => <ConnectionCard key={c.id} c={c} provider={providers.find((p) => p.key === c.provider)!} onChange={refresh} />)}
      <Dialog
        open={!!form}
        onOpenChange={(o) => !o && setForm(null)}
        title={`Ligar ${prov?.name ?? ""}`}
        description="A ligação começa em modo de teste: nenhum contacto é enviado até ativar o modo de produção."
        footer={<><Button variant="ghost" onClick={() => setForm(null)}>Cancelar</Button><Button loading={create.isPending} disabled={!prov?.fields.filter((f) => f.required).every((f) => form?.values[f.key]?.trim())} onClick={() => create.mutate()}>Guardar</Button></>}
      >
        <div className="space-y-3">
          {prov?.fields.map((f) => (
            <Field key={f.key} label={f.label + (f.required ? "" : " (opcional)")}>
              <Input type={f.secret ? "password" : "text"} autoComplete="off" value={form?.values[f.key] ?? ""} onChange={(e) => setForm({ ...form!, values: { ...form!.values, [f.key]: e.target.value } })} />
            </Field>
          ))}
        </div>
      </Dialog>
    </div>
  );
}

function ConnectionCard({ c, provider, onChange }: { c: Conn; provider: Provider; onChange: () => void }) {
  const [edit, setEdit] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [live, setLive] = useState(false);
  const [del, setDel] = useState(false);
  const run = (path: string, ok: string) => async () => {
    const r = await api<{ ok: boolean; message: string }>(`/newsletters/connections/${c.id}/${path}`, { method: "POST" });
    if (r.ok) toast.success(r.message || ok); else toast.error(r.message);
    onChange();
  };
  const test = useMutation({ mutationFn: run("test", "Ligação válida."), onError: (e) => toast.error(errMsg(e)) });
  const sync = useMutation({ mutationFn: run("sync", "Sincronizado."), onError: (e) => toast.error(errMsg(e)) });
  const save = useMutation({
    mutationFn: () => {
      const config: Record<string, string> = {}; const secrets: Record<string, string> = {};
      provider.fields.forEach((f) => { const v = values[f.key]?.trim(); if (v !== undefined && v !== "") (f.secret ? secrets : config)[f.key] = v; });
      return api(`/newsletters/connections/${c.id}`, { method: "PATCH", body: { config, secrets } });
    },
    onSuccess: () => { toast.success("Configuração guardada."); setEdit(false); setValues({}); onChange(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const mode = useMutation({
    mutationFn: (m: "test" | "live") => api(`/newsletters/connections/${c.id}/mode`, { method: "POST", body: { mode: m, confirm: true } }),
    onSuccess: () => { setLive(false); toast.success("Modo atualizado."); onChange(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const remove = useMutation({
    mutationFn: () => api(`/newsletters/connections/${c.id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Ligação removida (as estatísticas sincronizadas também)."); setDel(false); onChange(); },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{c.name}</h3>
        <Badge className={STATUS[c.status].cls}>{STATUS[c.status].label}</Badge>
        <Badge className={c.mode === "live" ? "bg-red-500/15 text-red-700" : "bg-amber-500/15 text-amber-700"}>{c.mode === "live" ? "Produção" : "Teste"}</Badge>
        {c.is_demo && <Badge className="bg-brand/15">DEMONSTRAÇÃO</Badge>}
        <span className="ml-auto text-xs text-muted">Última sincronização: {fmtDateTime(c.last_sync_at)}</span>
      </div>
      {c.last_error && <p className="mt-2 text-xs text-red-600">{c.last_error}</p>}
      {c.missing.length > 0 && <p className="mt-2 text-xs text-amber-700">Em falta: {c.missing.join(", ")}</p>}
      {c.is_demo ? (
        <p className="mt-2 text-xs text-muted">Ligação fictícia: não comunica com nenhuma plataforma.</p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="outline" loading={test.isPending} onClick={() => test.mutate()}>Testar ligação</Button>
          <Button size="sm" variant="outline" loading={sync.isPending} onClick={() => sync.mutate()}><RefreshCw className="h-4 w-4" /> Sincronizar</Button>
          <Button size="sm" variant="outline" onClick={() => setEdit(!edit)}>Configurar</Button>
          {c.mode === "test"
            ? <Button size="sm" variant="outline" disabled={c.missing.length > 0} onClick={() => setLive(true)}>Ativar produção</Button>
            : <Button size="sm" variant="outline" loading={mode.isPending} onClick={() => mode.mutate("test")}>Voltar a teste</Button>}
          <Button size="sm" variant="ghost" className="text-red-600" onClick={() => setDel(true)}><Trash2 className="h-4 w-4" /> Remover</Button>
        </div>
      )}
      {edit && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {provider.fields.map((f) => (
            <Field key={f.key} label={f.label} hint={f.secret && c.secrets_set.includes(f.key) ? "Guardada. Preencha só para substituir." : undefined}>
              <Input type={f.secret ? "password" : "text"} autoComplete="off" placeholder={f.secret ? "••••••" : c.config[f.key] ?? ""} value={values[f.key] ?? ""} onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
            </Field>
          ))}
          <div className="sm:col-span-2"><Button size="sm" loading={save.isPending} onClick={() => save.mutate()}>Guardar configuração</Button></div>
        </div>
      )}
      <Dialog open={live} onOpenChange={setLive} title="Ativar modo de produção"
        footer={<><Button variant="ghost" onClick={() => setLive(false)}>Cancelar</Button><Button loading={mode.isPending} onClick={() => mode.mutate("live")}>Ativar</Button></>}>
        <p className="text-sm">Em produção, o botão «Enviar contactos» adiciona contactos com consentimento às listas de {c.provider_name}. O CRM continua a não criar nem enviar campanhas. A ligação é testada antes de ativar.</p>
      </Dialog>
      <Dialog open={del} onOpenChange={setDel} title="Remover ligação"
        footer={<><Button variant="ghost" onClick={() => setDel(false)}>Cancelar</Button><Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>Remover</Button></>}>
        <p className="text-sm">A chave de API e as estatísticas sincronizadas desta ligação são apagadas do CRM. Nada é alterado na plataforma.</p>
      </Dialog>
    </Card>
  );
}
