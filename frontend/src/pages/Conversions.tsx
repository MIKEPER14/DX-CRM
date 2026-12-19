import { Fragment, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Repeat, Save, Send } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, fmtEUR } from "@/lib/format";
import type { ConversionEvent, ConversionSettings, IntegrationsOverview, Opportunity, Paged } from "@/lib/types";
import { useSession } from "@/state/session";

const STATUS: Record<ConversionEvent["status"], { label: string; cls: string }> = {
  test: { label: "Teste (não enviado)", cls: "bg-sky-500/15 text-sky-700" },
  skipped: { label: "Ignorado", cls: "bg-slate-500/15 text-slate-600" },
  pending_credentials: { label: "Pendente de credenciais", cls: "bg-amber-500/15 text-amber-700" },
  queued: { label: "Na fila para envio", cls: "bg-violet-500/15 text-violet-700" },
  sent: { label: "Enviado", cls: "bg-emerald-500/15 text-emerald-700" },
  error: { label: "Erro", cls: "bg-red-500/15 text-red-700" },
};

interface PreviewResult {
  event: string;
  results: { platform: string; enabled: boolean; status: ConversionEvent["status"]; reason: string; payload: Record<string, unknown> }[];
}

interface GoogleAction { resource_name: string; name: string | null; status: string | null }

function SettingsCard() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["conv-settings", tenantId], queryFn: () => api<ConversionSettings>("/conversions/settings") });
  const { data: ov } = useQuery({ queryKey: ["integrations-overview", tenantId], queryFn: () => api<IntegrationsOverview>("/integrations") });
  const [f, setF] = useState<ConversionSettings | null>(null);
  const [token, setToken] = useState("");
  const [confirmLive, setConfirmLive] = useState(false);
  useEffect(() => { if (data) setF(data); }, [data]);
  const customers = ov?.assets.filter((a) => a.kind === "ads_customer") ?? [];
  const customerLinked = !!f?.google_customer_id && customers.some((a) => a.external_id === f.google_customer_id);
  const { data: actions, error: actionsError } = useQuery({
    queryKey: ["gads-actions", tenantId, f?.google_customer_id],
    queryFn: () => api<GoogleAction[]>("/integrations/google-ads/conversion-actions", { query: { customer_id: f!.google_customer_id! } }),
    enabled: customerLinked,
    retry: false,
  });
  const save = useMutation({
    mutationFn: (extra: { meta_capi_token?: string } = {}) => {
      const { live_available: _a, live_note: _b, live_problems: _c, meta_capi_token_set: _d, ...body } = f!;
      return api<ConversionSettings>("/conversions/settings", { method: "PUT", body: { ...body, ...(token ? { meta_capi_token: token } : {}), ...extra } });
    },
    onSuccess: (r) => {
      qc.setQueryData(["conv-settings", tenantId], r);
      setToken("");
      setConfirmLive(false);
      qc.invalidateQueries({ queryKey: ["catalog"] });
      toast.success(r.mode === "live" ? "Guardado. Modo de produção ativo: os novos eventos são enviados às plataformas." : "Configuração guardada.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const send = useMutation({
    mutationFn: () => api<{ sent: number; error: number; waiting: number }>("/conversions/send", { method: "POST" }),
    onSuccess: (r) => {
      toast.success(`Enviados: ${r.sent} · com erro: ${r.error} · em espera: ${r.waiting}`);
      qc.invalidateQueries({ queryKey: ["conv-events"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (!f) return <Spinner />;
  const set = (patch: Partial<ConversionSettings>) => setF({ ...f, ...patch });
  const goingLive = f.mode === "live" && data?.mode !== "live";
  const actionField = (key: "google_action_qualified" | "google_action_won", lbl: string, ph: string) => (
    <Field label={lbl}>
      {actions?.length ? (
        <Select value={f[key] ?? ""} onChange={(e) => set({ [key]: e.target.value || null })}>
          <option value="">Não enviar este evento</option>
          {f[key] && !actions.some((a) => a.resource_name === f[key]) && <option value={f[key]!}>{f[key]}</option>}
          {actions.map((a) => <option key={a.resource_name} value={a.resource_name}>{a.name ?? a.resource_name}{a.status && a.status !== "ENABLED" ? ` (${a.status})` : ""}</option>)}
        </Select>
      ) : (
        <Input value={f[key] ?? ""} onChange={(e) => set({ [key]: e.target.value || null })} placeholder={ph} />
      )}
    </Field>
  );
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">Configuração</h3>
        {data?.mode === "live" ? (
          <Badge className="bg-emerald-500/15 text-emerald-700"><Send className="h-3 w-3" /> Modo de produção</Badge>
        ) : (
          <Badge className="bg-sky-500/15 text-sky-700"><FlaskConical className="h-3 w-3" /> Modo de teste</Badge>
        )}
      </div>
      <p className="mt-1 text-sm text-muted">{f.live_note}</p>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <div className="space-y-3 rounded-xl border p-3">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.google_enabled} onChange={(e) => set({ google_enabled: e.target.checked })} />
            Google Ads — conversões offline
          </label>
          <Field label="Conta Google Ads" hint={customers.length ? "Contas ligadas em Integrações" : "Ligue a conta Google em Integrações para enviar"}>
            {customers.length ? (
              <Select value={f.google_customer_id ?? ""} onChange={(e) => set({ google_customer_id: e.target.value || null })}>
                <option value="">Escolha a conta</option>
                {f.google_customer_id && !customerLinked && <option value={f.google_customer_id}>{f.google_customer_id} (não ligada)</option>}
                {customers.map((a) => <option key={a.id} value={a.external_id}>{a.name} · {a.external_id}</option>)}
              </Select>
            ) : (
              <Input value={f.google_customer_id ?? ""} onChange={(e) => set({ google_customer_id: e.target.value || null })} placeholder="123-456-7890" />
            )}
          </Field>
          {actionField("google_action_qualified", "Ação de conversão — lead qualificada", "Ex.: CRM - Lead qualificada")}
          {actionField("google_action_won", "Ação de conversão — venda ganha", "Ex.: CRM - Venda")}
          {actionsError && <p className="text-xs text-red-600">{(actionsError as ApiError).message}</p>}
          {customerLinked && actions && !actions.length && <p className="text-xs text-amber-700">Esta conta não tem ações do tipo «Importação de cliques». Crie-as no Google Ads (Objetivos → Conversões).</p>}
          <p className="text-xs text-muted">Só são preparadas conversões de oportunidades com gclid, gbraid ou wbraid e consentimento de marketing.</p>
        </div>
        <div className="space-y-3 rounded-xl border p-3">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.meta_enabled} onChange={(e) => set({ meta_enabled: e.target.checked })} />
            Meta — Conversions API
          </label>
          <Field label="ID do pixel / conjunto de dados"><Input value={f.meta_pixel_id ?? ""} onChange={(e) => set({ meta_pixel_id: e.target.value || null })} /></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Evento — lead qualificada"><Input value={f.meta_event_qualified} onChange={(e) => set({ meta_event_qualified: e.target.value })} /></Field>
            <Field label="Evento — venda ganha"><Input value={f.meta_event_won} onChange={(e) => set({ meta_event_won: e.target.value })} /></Field>
          </div>
          <Field label="Token da Conversions API" hint="Gestor de Eventos → conjunto de dados → Definições → Gerar token de acesso. Fica cifrado e nunca é mostrado.">
            <div className="flex gap-2">
              <Input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder={f.meta_capi_token_set ? "•••••••• (guardado)" : "Colar o token"} />
              {f.meta_capi_token_set && <Button variant="outline" onClick={() => save.mutate({ meta_capi_token: "" })}>Remover</Button>}
            </div>
          </Field>
          <Field label="Código de evento de teste (opcional)" hint="Com código, a Meta mostra os eventos em «Testar eventos» sem os contar nas campanhas.">
            <Input value={f.meta_test_event_code ?? ""} onChange={(e) => set({ meta_test_event_code: e.target.value || null })} placeholder="TEST12345" />
          </Field>
          <p className="text-xs text-muted">Email e telefone são enviados apenas em hash SHA-256, e só com consentimento de marketing.</p>
        </div>
      </div>
      {f.mode === "live" && f.live_problems.length > 0 && (
        <div className="mt-3 rounded-lg bg-amber-500/10 p-3 text-sm text-amber-800 dark:text-amber-300">
          Para o modo de produção falta:
          <ul className="mt-1 list-disc pl-5">{f.live_problems.map((p) => <li key={p}>{p}</li>)}</ul>
          <span className="text-xs">(a lista atualiza depois de guardar)</span>
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <label className="flex items-center gap-2 text-sm text-muted">
          Modo:
          <Select className="h-9 w-64" value={f.mode} onChange={(e) => set({ mode: e.target.value as ConversionSettings["mode"] })}>
            <option value="test">Teste (prepara, não envia)</option>
            <option value="live">Produção (envia às plataformas)</option>
          </Select>
        </label>
        <div className="flex gap-2">
          {data?.mode === "live" && <Button variant="outline" loading={send.isPending} onClick={() => send.mutate()}><Send className="h-4 w-4" /> Enviar agora</Button>}
          <Button loading={save.isPending && !confirmLive} onClick={() => (goingLive ? setConfirmLive(true) : save.mutate({}))}><Save className="h-4 w-4" /> Guardar</Button>
        </div>
      </div>
      <p className="mt-2 text-xs text-muted">
        Os eventos são criados quando uma oportunidade atinge a fase marcada como «qualificada» ou é ganha. Cada evento de cada oportunidade é preparado uma única vez (deduplicação).
        Em produção, os eventos novos ficam «Na fila» e são enviados automaticamente a cada poucos minutos; os eventos criados em modo de teste nunca são enviados.
      </p>
      <Dialog open={confirmLive} onOpenChange={setConfirmLive} title="Ativar o modo de produção?"
        description="A partir de agora, as conversões das oportunidades desta empresa passam a ser enviadas ao Google Ads e/ou à Meta."
        footer={<>
          <Button variant="outline" onClick={() => setConfirmLive(false)}>Cancelar</Button>
          <Button loading={save.isPending} onClick={() => save.mutate({})}>Ativar e guardar</Button>
        </>}>
        <p className="text-sm">
          Isto afeta as campanhas reais do cliente (a otimização das licitações usa estas conversões). Confirme que as ações de conversão e o pixel são os corretos.
          {f.meta_test_event_code ? " Com o código de teste preenchido, a Meta só mostra os eventos em «Testar eventos»." : ""}
        </p>
      </Dialog>
    </Card>
  );
}

function PreviewCard() {
  const [search, setSearch] = useState("");
  const [oppId, setOppId] = useState("");
  const [event, setEvent] = useState("won");
  const { data: found } = useQuery({
    queryKey: ["opp-search-conv", search],
    queryFn: () => api<Paged<Opportunity & { stage_name: string }>>("/opportunities", { query: { search, page_size: 20 } }),
  });
  const run = useMutation({
    mutationFn: () => api<PreviewResult>("/conversions/preview", { method: "POST", body: { opportunity_id: oppId, event } }),
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Card className="p-4">
      <h3 className="font-semibold">Pré-visualizar um evento</h3>
      <p className="mt-1 text-sm text-muted">Mostra o que seria preparado para uma oportunidade, sem gravar nem enviar nada.</p>
      <div className="mt-3 grid gap-2 md:grid-cols-[1fr_1fr_10rem_auto]">
        <Input placeholder="Procurar oportunidade…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <Select value={oppId} onChange={(e) => setOppId(e.target.value)} aria-label="Oportunidade">
          <option value="">Escolha a oportunidade</option>
          {found?.items.map((o) => <option key={o.id} value={o.id}>{o.title} · {o.stage_name}</option>)}
        </Select>
        <Select value={event} onChange={(e) => setEvent(e.target.value)} aria-label="Evento">
          <option value="qualified">Lead qualificada</option>
          <option value="won">Venda ganha</option>
        </Select>
        <Button variant="outline" disabled={!oppId} loading={run.isPending} onClick={() => run.mutate()}>Pré-visualizar</Button>
      </div>
      {run.data && (
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {run.data.results.map((r) => (
            <div key={r.platform} className="rounded-xl border p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <b>{r.platform === "google_ads" ? "Google Ads" : "Meta CAPI"}</b>
                <Badge className={STATUS[r.status]?.cls}>{STATUS[r.status]?.label ?? r.status}</Badge>
                {!r.enabled && <Badge>Plataforma desativada</Badge>}
              </div>
              <div className="mt-1 text-muted">{r.reason}</div>
              {Object.keys(r.payload).length > 0 && <pre className="mt-2 max-h-60 overflow-auto rounded-lg surface-2 p-2 text-xs">{JSON.stringify(r.payload, null, 2)}</pre>}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function ConversionsInner() {
  const { tenantId } = useSession();
  const [status, setStatus] = useState("");
  const [platform, setPlatform] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const { data: events, isLoading } = useQuery({
    queryKey: ["conv-events", tenantId, status, platform],
    queryFn: () => api<ConversionEvent[]>("/conversions/events", { query: { status: status || undefined, platform: platform || undefined, limit: 200 } }),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Conversões offline" subtitle="Google Ads (conversões offline) e Meta (Conversions API) a partir do funil comercial. Em modo de teste nada é enviado." />
      <SettingsCard />
      <PreviewCard />
      <Card className="p-0">
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <h3 className="font-semibold">Registo de eventos</h3>
          <Select className="ml-auto h-9 w-56" value={platform} onChange={(e) => setPlatform(e.target.value)} aria-label="Plataforma">
            <option value="">Todas as plataformas</option>
            <option value="google_ads">Google Ads</option>
            <option value="meta">Meta</option>
          </Select>
          <Select className="h-9 w-52" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
            <option value="">Todos os estados</option>
            {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </Select>
        </div>
        {isLoading ? <Spinner /> : !events?.length ? (
          <Empty title="Sem eventos" icon={<Repeat className="h-8 w-8" />}>Ative uma plataforma e mova oportunidades para a fase qualificada ou ganha.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Plataforma</th><th className="px-3 py-2">Evento</th><th className="px-3 py-2">Oportunidade</th><th className="px-3 py-2 text-right">Valor</th><th className="px-3 py-2">Estado</th></tr>
              </thead>
              <tbody>
                {events.map((e) => (
                  <Fragment key={e.id}>
                    <tr className="cursor-pointer border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03]" onClick={() => setOpen(open === e.id ? null : e.id)}>
                      <td className="whitespace-nowrap px-3 py-2">{fmtDateTime(e.occurred_at)}</td>
                      <td className="px-3 py-2">{e.platform_label}</td>
                      <td className="px-3 py-2">{e.event_label}</td>
                      <td className="px-3 py-2">{e.opportunity_title ?? "—"}{e.contact_name ? <span className="text-muted"> · {e.contact_name}</span> : null}{e.is_demo && <Badge className="ml-1 bg-brand/15 text-brand-600">DEMO</Badge>}</td>
                      <td className="px-3 py-2 text-right">{e.value != null ? fmtEUR(e.value) : "—"}</td>
                      <td className="px-3 py-2"><Badge className={STATUS[e.status]?.cls}>{STATUS[e.status]?.label ?? e.status}</Badge></td>
                    </tr>
                    {open === e.id && (
                      <tr className="border-t">
                        <td colSpan={6} className="px-3 py-2">
                          <div className="text-xs text-muted">{e.reason} · chave de deduplicação {e.event_key}{e.attempts ? ` · tentativas: ${e.attempts}` : ""}{e.sent_at ? ` · enviado ${fmtDateTime(e.sent_at)}` : ""}</div>
                          {e.response && <pre className="mt-1 max-h-40 overflow-auto rounded-lg surface-2 p-2 text-xs">Resposta: {JSON.stringify(e.response, null, 2)}</pre>}
                          {Object.keys(e.payload).length > 0 && <pre className="mt-1 max-h-60 overflow-auto rounded-lg surface-2 p-2 text-xs">{JSON.stringify(e.payload, null, 2)}</pre>}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

export default function ConversionsPage() {
  return <RequireTenant><ConversionsInner /></RequireTenant>;
}
