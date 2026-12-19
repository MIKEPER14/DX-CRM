import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, FlaskConical, KeyRound, Pencil, Plus, Power, Webhook as WebhookIcon } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useFacets, usePipelines } from "@/lib/hooks";
import { useSession } from "@/state/session";

interface Hook {
  id: string;
  name: string;
  kind: string;
  form_name: string | null;
  source: string | null;
  channel: string;
  pipeline_id: string;
  stage_id: string;
  default_tags: string[];
  field_mapping: Record<string, string>;
  assign_owner_ids: string[];
  is_active: boolean;
  is_demo: boolean;
  url: string;
  secret?: string;
  stats: Record<string, number>;
  last_received_at: string | null;
}
interface HookEvent {
  id: string;
  status: string;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  error: string | null;
  received_at: string;
}

const KINDS: Record<string, string> = {
  generic: "Webhook genérico",
  wordpress: "WordPress",
  elementor: "Elementor",
  cf7: "Contact Form 7",
  gravity: "Gravity Forms",
  meta: "Meta Lead Ads",
  rafael: "Rafael IA",
  n8n: "n8n",
  zapier: "Zapier",
  infinity: "Infinity Response",
};
const CHANNELS = { website: "Formulário website", whatsapp: "WhatsApp", chat: "Chat / Agente", email: "Email", telefone: "Telefone" };
const MAP_FIELDS = ["first_name", "last_name", "full_name", "email", "phone", "company_name", "message", "service", "budget", "utm_source", "utm_medium", "utm_campaign", "gclid", "fbclid"];

const SAMPLE = {
  name: "Maria Exemplo",
  email: "maria@exemplo.example",
  phone: "912 345 678",
  company: "Exemplo Lda.",
  service: "Google Ads",
  message: "Gostava de receber uma proposta.",
  utm_source: "google",
  utm_medium: "cpc",
  utm_campaign: "Pesquisa | Serviços",
  gclid: "TESTE-123",
  landing_page: "https://www.exemplo.example/contactos",
  consent: "sim",
};

function copy(text: string) {
  navigator.clipboard?.writeText(text).then(() => toast.success("Copiado."), () => toast.error("Não foi possível copiar."));
}

function HookForm({ open, onOpenChange, hook }: { open: boolean; onOpenChange: (o: boolean) => void; hook: Hook | null }) {
  const qc = useQueryClient();
  const { data: pipelines } = usePipelines();
  const { data: facets } = useFacets();
  const blank = { name: "", kind: "generic", form_name: "", source: "", channel: "website", pipeline_id: "", stage_id: "", default_tags: "", field_mapping: {} as Record<string, string>, assign_owner_ids: [] as string[], is_active: true };
  const [f, setF] = useState(blank);
  useEffect(() => {
    if (!open) return;
    if (hook)
      setF({ name: hook.name, kind: hook.kind, form_name: hook.form_name ?? "", source: hook.source ?? "", channel: hook.channel, pipeline_id: hook.pipeline_id, stage_id: hook.stage_id, default_tags: hook.default_tags.join(", "), field_mapping: hook.field_mapping, assign_owner_ids: hook.assign_owner_ids, is_active: hook.is_active });
    else {
      const p = pipelines?.find((x) => x.is_default) ?? pipelines?.[0];
      setF({ ...blank, pipeline_id: p?.id ?? "", stage_id: p?.stages[0]?.id ?? "" });
    }
  }, [open, hook, pipelines]); // eslint-disable-line react-hooks/exhaustive-deps
  const pipeline = pipelines?.find((p) => p.id === f.pipeline_id);
  const save = useMutation({
    mutationFn: () => {
      const body = {
        ...f,
        form_name: f.form_name || null,
        source: f.source || null,
        default_tags: f.default_tags.split(",").map((t) => t.trim()).filter(Boolean),
        field_mapping: Object.fromEntries(Object.entries(f.field_mapping).filter(([, v]) => v.trim())),
      };
      return hook ? api<Hook>(`/webhooks/${hook.id}`, { method: "PUT", body }) : api<Hook>("/webhooks", { method: "POST", body });
    },
    onSuccess: () => {
      toast.success(hook ? "Webhook atualizado." : "Webhook criado.");
      qc.invalidateQueries({ queryKey: ["webhooks"] });
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title={hook ? "Editar webhook" : "Novo webhook"}
      description="As leads recebidas entram no funil e coluna escolhidos. Contactos repetidos são deduplicados."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={save.isPending} disabled={!f.name.trim() || !f.stage_id} onClick={() => save.mutate()}>Guardar</Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nome"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: Formulário de contacto" autoFocus /></Field>
        <Field label="Tipo"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, channel: e.target.value === "rafael" ? "chat" : f.channel })}>{Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Formulário associado"><Input value={f.form_name} onChange={(e) => setF({ ...f, form_name: e.target.value })} placeholder="Ex.: Pedido de orçamento" /></Field>
        <Field label="Canal de comunicação"><Select value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}>{Object.entries(CHANNELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Origem por omissão" hint="Usada quando o pedido não traz UTMs nem gclid/fbclid."><Input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} placeholder="Ex.: website" /></Field>
        <Field label="Tags automáticas (vírgulas)"><Input value={f.default_tags} onChange={(e) => setF({ ...f, default_tags: e.target.value })} /></Field>
        <Field label="Funil de destino">
          <Select value={f.pipeline_id} onChange={(e) => { const p = pipelines?.find((x) => x.id === e.target.value); setF({ ...f, pipeline_id: e.target.value, stage_id: p?.stages[0]?.id ?? "" }); }}>
            {pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Coluna de destino">
          <Select value={f.stage_id} onChange={(e) => setF({ ...f, stage_id: e.target.value })}>
            {pipeline?.stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <div className="sm:col-span-2">
          <div className="mb-1.5 text-xs font-medium text-muted">Atribuir comerciais (rotativo)</div>
          <div className="flex flex-wrap gap-2">
            {facets?.owners.length ? facets.owners.map((o) => (
              <label key={o.id} className="flex items-center gap-1.5 rounded-lg border px-2 py-1 text-sm">
                <input type="checkbox" className="accent-[#FF6600]" checked={f.assign_owner_ids.includes(o.id)} onChange={() => setF({ ...f, assign_owner_ids: f.assign_owner_ids.includes(o.id) ? f.assign_owner_ids.filter((x) => x !== o.id) : [...f.assign_owner_ids, o.id] })} />
                {o.name}
              </label>
            )) : <span className="text-sm text-muted">Sem comerciais nesta empresa.</span>}
          </div>
        </div>
        <details className="sm:col-span-2 rounded-lg border p-3">
          <summary className="cursor-pointer text-sm font-medium">Mapeamento de campos (opcional)</summary>
          <p className="mt-2 text-xs text-muted">Por omissão reconhecemos nomes comuns (name, nome, your-email, telefone, utm_*…). Indique aqui o nome do campo do seu formulário quando for diferente. Aceita caminhos como <code>fields.email</code>.</p>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {MAP_FIELDS.map((k) => (
              <label key={k} className="flex items-center gap-2 text-sm">
                <span className="w-28 shrink-0 text-xs text-muted">{k}</span>
                <Input className="h-8" value={f.field_mapping[k] ?? ""} onChange={(e) => setF({ ...f, field_mapping: { ...f.field_mapping, [k]: e.target.value } })} />
              </label>
            ))}
          </div>
        </details>
      </div>
    </Dialog>
  );
}

function HookDetail({ hook, onClose }: { hook: Hook; onClose: () => void }) {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"ligacao" | "teste" | "registos">("ligacao");
  const { data: full } = useQuery({ queryKey: ["webhook", hook.id], queryFn: () => api<Hook>(`/webhooks/${hook.id}`) });
  const { data: events, refetch } = useQuery({ queryKey: ["webhook-events", hook.id], queryFn: () => api<HookEvent[]>(`/webhooks/${hook.id}/events`), enabled: tab === "registos" });
  const [payload, setPayload] = useState(JSON.stringify(SAMPLE, null, 2));
  const [result, setResult] = useState<{ ok: boolean; error: string | null; normalized: Record<string, unknown>; note: string } | null>(null);
  const test = useMutation({
    mutationFn: () => {
      let parsed: unknown;
      try {
        parsed = JSON.parse(payload);
      } catch {
        throw new ApiError(400, "O exemplo não é JSON válido.", null);
      }
      return api<typeof result>(`/webhooks/${hook.id}/test`, { method: "POST", body: { payload: parsed } });
    },
    onSuccess: (r) => setResult(r),
    onError: (e: ApiError) => toast.error(e.message),
  });
  const rotate = useMutation({
    mutationFn: () => api(`/webhooks/${hook.id}/rotate-secret`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Novo token gerado. Atualize-o no formulário de origem.");
      qc.invalidateQueries({ queryKey: ["webhook", hook.id] });
    },
  });
  const curl = full?.secret
    ? `curl -X POST "${full.url}" \\\n  -H "Content-Type: application/json" \\\n  -H "X-DX-Webhook-Token: ${full.secret}" \\\n  -d '{"name":"Nome Apelido","email":"email@exemplo.pt","phone":"912345678","utm_source":"google","utm_medium":"cpc","utm_campaign":"Campanha","event_id":"id-unico-123"}'`
    : "";
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={hook.name} description={KINDS[hook.kind]} wide>
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "ligacao", label: "Ligação e documentação" }, { key: "teste", label: "Testar" }, { key: "registos", label: "Registos recebidos" }]} />
      <div className="mt-4">
        {tab === "ligacao" && (
          <div className="space-y-3 text-sm">
            <Field label="URL do webhook (POST)">
              <div className="flex gap-2"><Input readOnly value={full?.url ?? ""} /><Button variant="outline" size="icon" onClick={() => copy(full?.url ?? "")} aria-label="Copiar URL"><Copy className="h-4 w-4" /></Button></div>
            </Field>
            <Field label="Token (cabeçalho X-DX-Webhook-Token ou parâmetro ?token=)">
              <div className="flex gap-2">
                <Input readOnly type="password" value={full?.secret ?? ""} />
                <Button variant="outline" size="icon" onClick={() => copy(full?.secret ?? "")} aria-label="Copiar token"><Copy className="h-4 w-4" /></Button>
                <Button variant="outline" loading={rotate.isPending} onClick={() => rotate.mutate()}><KeyRound className="h-4 w-4" /> Regenerar</Button>
              </div>
            </Field>
            <div className="rounded-lg surface-2 p-3 text-xs">
              <p className="mb-1 font-medium">Exemplo (cURL)</p>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all">{curl}</pre>
            </div>
            <ul className="list-disc space-y-1 pl-5 text-xs text-muted">
              <li>Aceita JSON ou formulário (application/x-www-form-urlencoded), como enviado por Contact Form 7, Elementor e Gravity Forms.</li>
              <li>É necessário um email válido ou um telefone. Números portugueses de 9 dígitos são normalizados para +351.</li>
              <li>Idempotência: envie <code>event_id</code> (ou o cabeçalho <code>Idempotency-Key</code>) para que reenvios não criem duplicados.</li>
              <li>Campos de atribuição guardados: utm_*, gclid, gbraid, wbraid, fbclid, landing_page, referrer, campaign_id, ad_id, adset_id, form_id.</li>
              <li>Rafael IA: envie também business_area, need, budget_eur, urgency, lead_score, commercial_summary, conversation_id, etc.</li>
              <li>Documentação completa em docs/integracoes.md.</li>
            </ul>
          </div>
        )}
        {tab === "teste" && (
          <div className="space-y-3">
            <Field label="Exemplo de dados (JSON)" hint="O teste valida e mapeia os dados sem criar contactos, leads ou oportunidades.">
              <Textarea rows={10} className="font-mono text-xs" value={payload} onChange={(e) => setPayload(e.target.value)} />
            </Field>
            <Button loading={test.isPending} onClick={() => test.mutate()}><FlaskConical className="h-4 w-4" /> Testar mapeamento</Button>
            {result && (
              <div className={`rounded-lg border p-3 text-sm ${result.ok ? "border-green-300" : "border-red-300"}`}>
                <div className="font-medium">{result.ok ? "Dados válidos" : `Erro: ${result.error}`}</div>
                <div className="text-xs text-muted">{result.note}</div>
                {result.ok && <pre className="mt-2 max-h-64 overflow-auto text-xs">{JSON.stringify(result.normalized, null, 2)}</pre>}
              </div>
            )}
          </div>
        )}
        {tab === "registos" && (
          <div className="space-y-2">
            <div className="flex justify-end"><Button size="sm" variant="ghost" onClick={() => refetch()}>Atualizar</Button></div>
            {!events?.length && <Empty title="Ainda não foram recebidos pedidos" />}
            {events?.map((e) => (
              <details key={e.id} className="rounded-lg border p-2 text-sm">
                <summary className="flex cursor-pointer items-center gap-2">
                  <Badge className={e.status === "processed" ? "bg-green-100 text-green-700" : e.status === "error" ? "bg-red-100 text-red-700" : ""}>
                    {{ processed: "Processado", duplicate: "Duplicado", error: "Erro", test: "Teste" }[e.status] ?? e.status}
                  </Badge>
                  <span className="text-xs text-muted">{fmtDateTime(e.received_at)}</span>
                  {e.error && <span className="truncate text-xs text-red-600">{e.error}</span>}
                </summary>
                <pre className="mt-2 max-h-56 overflow-auto rounded surface-2 p-2 text-xs">{JSON.stringify({ payload: e.payload, resultado: e.result }, null, 2)}</pre>
              </details>
            ))}
          </div>
        )}
      </div>
    </Dialog>
  );
}

function WebhooksInner() {
  const qc = useQueryClient();
  const { tenantId } = useSession();
  const { data, isLoading } = useQuery({ queryKey: ["webhooks", tenantId], queryFn: () => api<Hook[]>("/webhooks") });
  const [form, setForm] = useState<{ open: boolean; hook: Hook | null }>({ open: false, hook: null });
  const [detail, setDetail] = useState<Hook | null>(null);
  const toggle = useMutation({
    mutationFn: (h: Hook) =>
      h.is_active
        ? api(`/webhooks/${h.id}`, { method: "DELETE" })
        : api(`/webhooks/${h.id}`, { method: "PUT", body: { ...h, is_active: true } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["webhooks"] }),
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div>
      <PageHeader
        title="Webhooks"
        subtitle="Gerador de endpoints para receber leads de websites, formulários, n8n, Zapier e do agente Rafael."
        actions={<Button onClick={() => setForm({ open: true, hook: null })}><Plus className="h-4 w-4" /> Novo webhook</Button>}
      />
      {isLoading ? (
        <Spinner />
      ) : !data?.length ? (
        <Card><Empty title="Ainda não existem webhooks" icon={<WebhookIcon className="h-8 w-8" />}>Crie um webhook e use o URL e o token no seu formulário ou ferramenta de automação.</Empty></Card>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {data.map((h) => (
            <Card key={h.id} className="p-4">
              <div className="flex items-start gap-3">
                <div className="rounded-lg bg-brand/10 p-2 text-brand"><WebhookIcon className="h-5 w-5" /></div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <h3 className="truncate font-semibold">{h.name}</h3>
                    {!h.is_active && <Badge className="bg-red-100 text-red-700">Desativado</Badge>}
                    {h.is_demo && <Badge>Demo</Badge>}
                  </div>
                  <div className="text-xs text-muted">{KINDS[h.kind]}{h.form_name ? ` · ${h.form_name}` : ""}</div>
                  <div className="mt-2 flex flex-wrap gap-3 text-xs text-muted">
                    <span>Processados: <b className="text-[var(--text)]">{h.stats.processed ?? 0}</b></span>
                    <span>Duplicados: {h.stats.duplicate ?? 0}</span>
                    <span>Erros: {h.stats.error ?? 0}</span>
                    <span>Último: {h.last_received_at ? fmtDateTime(h.last_received_at) : "—"}</span>
                  </div>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" onClick={() => setDetail(h)}>Ligação, teste e registos</Button>
                <Button size="sm" variant="outline" onClick={() => setForm({ open: true, hook: h })}><Pencil className="h-3.5 w-3.5" /> Editar</Button>
                <Button size="sm" variant="ghost" loading={toggle.isPending} onClick={() => toggle.mutate(h)}><Power className="h-3.5 w-3.5" /> {h.is_active ? "Desativar" : "Ativar"}</Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      <HookForm open={form.open} hook={form.hook} onOpenChange={(o) => setForm({ open: o, hook: o ? form.hook : null })} />
      {detail && <HookDetail hook={detail} onClose={() => setDetail(null)} />}
    </div>
  );
}



export default function WebhooksPage() {
  return (
    <RequireTenant>
      <WebhooksInner />
    </RequireTenant>
  );
}
