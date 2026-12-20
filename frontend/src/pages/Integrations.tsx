import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Copy, Plug, RefreshCw, Search, Unplug } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, PageHeader, Select, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";
import type { CatalogItem, IntegrationAsset, IntegrationConnection, IntegrationsOverview, ProviderKey, SyncRun } from "@/lib/types";
import { useSession } from "@/state/session";
import { copyText } from "./Forms";

const PROVIDERS: { key: Extract<ProviderKey, "google" | "meta">; name: string; covers: string }[] = [
  { key: "google", name: "Google", covers: "Google Analytics 4, Google Ads (também via MCC), Search Console e Google Business Profile" },
  { key: "meta", name: "Meta", covers: "Meta Ads (Facebook e Instagram), páginas do Facebook e contas de Instagram" },
];

const okCls = "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300";
const warnCls = "bg-amber-500/15 text-amber-800 dark:text-amber-300";
const errCls = "bg-red-500/15 text-red-700 dark:text-red-300";

export async function startOAuth(provider: ProviderKey, purpose: "marketing" | "calendar") {
  try {
    const { url } = await api<{ url: string }>(`/integrations/oauth/${provider}/start`, { method: "POST", body: { purpose } });
    window.location.assign(url);
  } catch (e) {
    toast.error((e as ApiError).message);
  }
}

/** Mostra o resultado do regresso da plataforma (?ligacao=ok|erro) e limpa o endereço. */
export function useOAuthReturn() {
  const [params, setParams] = useSearchParams();
  const [result, setResult] = useState<{ ok: boolean; text: string; warnings: string[] } | null>(null);
  useEffect(() => {
    const st = params.get("ligacao");
    if (!st) return;
    const warnings = (params.get("avisos") ?? "").split(" | ").filter(Boolean);
    const r = st === "ok"
      ? { ok: true, text: "Conta ligada com sucesso.", warnings }
      : { ok: false, text: params.get("motivo") ?? "Não foi possível ligar a conta.", warnings: [] };
    setResult(r);
    if (r.ok) toast.success(r.text);
    else toast.error(r.text);
    setParams({}, { replace: true });
  }, [params, setParams]);
  return result;
}

export function OAuthResult({ result }: { result: ReturnType<typeof useOAuthReturn> }) {
  if (!result) return null;
  return (
    <Card className={`mb-4 p-3 text-sm ${result.ok ? "border-emerald-500/40" : "border-red-500/40"}`}>
      <div className="flex items-center gap-2 font-medium">
        {result.ok ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <AlertTriangle className="h-4 w-4 text-red-600" />}
        {result.text}
      </div>
      {result.warnings.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-muted">
          {result.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
    </Card>
  );
}

function ProviderCard({ p, data, connections }: { p: (typeof PROVIDERS)[number]; data: IntegrationsOverview; connections: IntegrationConnection[] }) {
  const st = data.providers[p.key];
  return (
    <Card className="flex flex-col p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{p.name}</h3>
          <p className="text-xs text-muted">{p.covers}</p>
        </div>
        {!st.configured ? (
          <Badge className={warnCls}>Pendente · requer credenciais</Badge>
        ) : connections.length ? (
          <Badge className={okCls}>{connections.length} conta(s) ligada(s)</Badge>
        ) : (
          <Badge className={okCls}>Pronto a ligar</Badge>
        )}
      </div>
      {!st.configured ? (
        <p className="mt-3 text-sm text-muted">
          Faltam no ficheiro <code>.env</code>: <b>{st.missing.join(", ")}</b>. Siga o guia <code>docs/ligacoes-plataformas.md</code> e reinicie o
          backend. Até lá não é possível ligar contas.
        </p>
      ) : (
        <p className="mt-3 text-sm text-muted">
          Cada cliente autoriza a sua própria conta. O DX-CRM só lê dados (não altera campanhas, orçamentos nem páginas) e guarda os tokens cifrados.
        </p>
      )}
      {p.key === "google" && st.configured && (st.ads_missing?.length ?? 0) > 0 && (
        <p className="mt-2 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-800 dark:text-amber-300">
          Google Ads fica de fora até indicar o developer token (GOOGLE_ADS_DEVELOPER_TOKEN). Analytics, Search Console e Business Profile já funcionam.
        </p>
      )}
      {p.key === "google" && st.ads_login_customer_id && (
        <p className="mt-2 text-xs text-muted">MCC configurada: {st.ads_login_customer_id} (contas geridas aparecem como recursos).</p>
      )}
      <div className="mt-3 text-xs text-muted">
        URI de redirecionamento a registar:
        <div className="mt-1 flex items-center gap-1">
          <code className="min-w-0 flex-1 truncate rounded surface-2 px-2 py-1">{st.redirect_uri}</code>
          <Button size="icon" variant="ghost" aria-label="Copiar URI" onClick={() => copyText(st.redirect_uri)}><Copy className="h-4 w-4" /></Button>
        </div>
      </div>
      {st.configured && (
        <Button className="mt-3 self-start" onClick={() => startOAuth(p.key, "marketing")}>
          <Plug className="h-4 w-4" /> {connections.length ? `Ligar outra conta ${p.name}` : `Ligar conta ${p.name}`}
        </Button>
      )}
    </Card>
  );
}

function ConnectionRow({ c, assets }: { c: IntegrationConnection; assets: number }) {
  const qc = useQueryClient();
  const { tenantId } = useSession();
  const [confirm, setConfirm] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["integrations-overview", tenantId] });
  const discover = useMutation({
    mutationFn: () => api<{ new: number; warnings: string[] }>(`/integrations/connections/${c.id}/discover`, { method: "POST" }),
    onSuccess: (r) => {
      toast.success(r.new ? `${r.new} recurso(s) novo(s) encontrado(s).` : "Sem recursos novos.");
      r.warnings.forEach((w) => toast.warning(w));
      refresh();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => api(`/integrations/connections/${c.id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Ligação removida."); setConfirm(false); refresh(); qc.invalidateQueries({ queryKey: ["catalog"] }); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div className="flex flex-wrap items-center gap-2 border-t px-3 py-2 text-sm">
      <div className="min-w-0 flex-1">
        <div className="font-medium">{c.provider === "google" ? "Google" : "Meta"} · {c.account_email ?? c.account_name ?? "Conta"}</div>
        <div className="text-xs text-muted">Ligada em {fmtDateTime(c.created_at)} · {assets} recurso(s)</div>
        {c.last_error && <div className="text-xs text-red-600">{c.last_error}</div>}
      </div>
      <Badge className={c.status === "active" ? okCls : errCls}>{c.status === "active" ? "Ativa" : "Requer nova autorização"}</Badge>
      {c.status !== "active" && <Button size="sm" variant="outline" onClick={() => startOAuth(c.provider, "marketing")}>Voltar a ligar</Button>}
      <Button size="sm" variant="outline" loading={discover.isPending} onClick={() => discover.mutate()}><Search className="h-4 w-4" /> Procurar recursos</Button>
      <Button size="sm" variant="ghost" onClick={() => setConfirm(true)}><Unplug className="h-4 w-4" /> Desligar</Button>
      <Dialog open={confirm} onOpenChange={setConfirm} title="Desligar esta conta?"
        description="A autorização é retirada na plataforma e os recursos desta ligação deixam de sincronizar."
        footer={<>
          <Button variant="outline" onClick={() => setConfirm(false)}>Cancelar</Button>
          <Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>Desligar e apagar dados</Button>
        </>}>
        <p className="text-sm">
          Serão apagados os dados já sincronizados de Google Analytics, Search Console, Business Profile e redes sociais desta ligação.
          As métricas de campanhas (Google Ads e Meta Ads) ficam guardadas no histórico.
        </p>
      </Dialog>
    </div>
  );
}

function AssetsTable({ assets, kinds, days }: { assets: IntegrationAsset[]; kinds: Record<string, string>; days: number }) {
  const qc = useQueryClient();
  const { tenantId } = useSession();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["integrations-overview", tenantId] });
    qc.invalidateQueries({ queryKey: ["sync-runs", tenantId] });
    qc.invalidateQueries({ queryKey: ["marketing"] });
    qc.invalidateQueries({ queryKey: ["catalog"] });
  };
  const toggle = useMutation({
    mutationFn: (a: IntegrationAsset) => api(`/integrations/assets/${a.id}`, { method: "PATCH", body: { enabled: !a.enabled } }),
    onSuccess: refresh,
    onError: (e: ApiError) => toast.error(e.message),
  });
  const [syncing, setSyncing] = useState<string | null>(null);
  const sync = useMutation({
    mutationFn: (a: IntegrationAsset) => {
      setSyncing(a.id);
      return api<{ status: string; rows: number; error: string | null }>(`/integrations/assets/${a.id}/sync`, { method: "POST", body: { days } });
    },
    onSuccess: (r) => {
      if (r.status === "ok") toast.success(`Sincronizado: ${fmtNum(r.rows)} registo(s).`);
      else toast.error(r.error ?? "A sincronização falhou.");
      refresh();
    },
    onError: (e: ApiError) => toast.error(e.message),
    onSettled: () => setSyncing(null),
  });
  const groups = Object.keys(kinds).map((k) => ({ kind: k, label: kinds[k], rows: assets.filter((a) => a.kind === k) })).filter((g) => g.rows.length);
  if (!groups.length) {
    return <Empty title="Sem recursos" icon={<Search className="h-8 w-8" />}>Ligue uma conta: as propriedades, contas de anúncios, sites e fichas aparecem aqui.</Empty>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="surface-2 text-left text-xs text-muted">
          <tr><th className="px-3 py-2">Usar</th><th className="px-3 py-2">Recurso</th><th className="px-3 py-2">Última sincronização</th><th className="px-3 py-2" /></tr>
        </thead>
        <tbody>
          {groups.map((g) => (
            <Fragment key={g.kind}>
              <tr className="border-t surface-2"><td colSpan={4} className="px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{g.label}</td></tr>
              {g.rows.map((a) => (
                <tr key={a.id} className="border-t align-top">
                  <td className="px-3 py-2">
                    <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={a.enabled} aria-label={`Usar ${a.name}`}
                      disabled={toggle.isPending} onChange={() => toggle.mutate(a)} />
                  </td>
                  <td className="px-3 py-2">
                    <div className="font-medium">{a.name}</div>
                    <div className="text-xs text-muted">{a.external_id}{a.parent_id ? ` · ${a.parent_id}` : ""}</div>
                  </td>
                  <td className="px-3 py-2 text-xs">
                    {a.last_sync_at ? fmtDateTime(a.last_sync_at) : "Nunca"}
                    {a.last_status === "error" && <div className="text-red-600">{a.last_error}</div>}
                    {a.last_status === "ok" && <Badge className={`ml-1 ${okCls}`}>OK</Badge>}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <Button size="sm" variant="outline" disabled={!a.enabled} title={a.enabled ? undefined : "Ative o recurso primeiro"}
                      loading={syncing === a.id} onClick={() => sync.mutate(a)}>
                      <RefreshCw className="h-4 w-4" /> Sincronizar agora
                    </Button>
                  </td>
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SyncRuns() {
  const { tenantId } = useSession();
  const { data } = useQuery({ queryKey: ["sync-runs", tenantId], queryFn: () => api<SyncRun[]>("/integrations/sync-runs", { query: { limit: 30 } }) });
  if (!data?.length) return null;
  return (
    <Card className="p-0">
      <h3 className="border-b p-3 font-semibold">Registo de sincronizações</h3>
      <div className="max-h-80 overflow-auto">
        <table className="w-full text-sm">
          <tbody>
            {data.map((r) => (
              <tr key={r.id} className="border-t first:border-t-0">
                <td className="whitespace-nowrap px-3 py-1.5 text-xs">{fmtDateTime(r.started_at)}</td>
                <td className="px-3 py-1.5">{r.kind_label} · {r.asset_name ?? "—"}</td>
                <td className="px-3 py-1.5 text-xs text-muted">{r.trigger === "auto" ? "Automática" : "Manual"}</td>
                <td className="px-3 py-1.5 text-xs">
                  {r.status === "ok" ? <Badge className={okCls}>{fmtNum(r.rows)} registos</Badge> : r.status === "error" ? <Badge className={errCls}>Erro</Badge> : <Badge>A decorrer</Badge>}
                  {r.error && <div className="text-red-600">{r.error}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function DirectConnections() {
  const { tenantId, tenant } = useSession();
  const [days, setDays] = useState(30);
  const { data, isLoading } = useQuery({ queryKey: ["integrations-overview", tenantId], queryFn: () => api<IntegrationsOverview>("/integrations"), enabled: !!tenantId });
  const counts = useMemo(() => {
    const m: Record<string, number> = {};
    data?.assets.forEach((a) => { m[a.connection_id] = (m[a.connection_id] ?? 0) + 1; });
    return m;
  }, [data]);
  if (!tenantId) {
    return <Card className="p-4 text-sm text-muted">Escolha uma empresa no seletor do topo para ligar as contas dela (Google Analytics, Google Ads, Meta, Search Console e Business Profile).</Card>;
  }
  if (isLoading || !data) return <Spinner />;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 lg:grid-cols-2">
        {PROVIDERS.map((p) => <ProviderCard key={p.key} p={p} data={data} connections={data.connections.filter((c) => c.provider === p.key)} />)}
      </div>
      {data.connections.length > 0 && (
        <Card className="p-0">
          <h3 className="p-3 font-semibold">Contas ligadas a {tenant?.name ?? "esta empresa"}</h3>
          {data.connections.map((c) => <ConnectionRow key={c.id} c={c} assets={counts[c.id] ?? 0} />)}
        </Card>
      )}
      {data.connections.length > 0 && (
        <Card className="p-0">
          <div className="flex flex-wrap items-center gap-2 border-b p-3">
            <div className="flex-1">
              <h3 className="font-semibold">Recursos encontrados</h3>
              <p className="text-xs text-muted">
                Marque só os que pertencem a esta empresa. Os recursos marcados sincronizam automaticamente a cada {Math.round(data.sync_interval_minutes / 60)} h.
              </p>
            </div>
            <label className="flex items-center gap-2 text-xs text-muted">
              Ao sincronizar agora, recolher
              <Select className="h-9 w-36" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                <option value={30}>30 dias</option>
                <option value={90}>90 dias</option>
                <option value={365}>365 dias</option>
              </Select>
            </label>
          </div>
          <AssetsTable assets={data.assets} kinds={data.kinds} days={days} />
        </Card>
      )}
      <SyncRuns />
    </div>
  );
}

const STATUS_BADGE: Record<CatalogItem["status"], { label: (i: CatalogItem) => string; cls: string }> = {
  connected: { label: () => "Ligada", cls: okCls },
  available: { label: () => "Disponível", cls: "bg-green-100 text-green-700 dark:bg-green-500/15 dark:text-green-300" },
  pending: { label: () => "Pendente · requer credenciais", cls: warnCls },
  planned: { label: (i) => `Não configurada · Fase ${i.phase}`, cls: "" },
};

function Catalog() {
  const { isAdmin, hasModule } = useSession();
  const { data, isLoading } = useQuery({ queryKey: ["catalog"], queryFn: () => api<CatalogItem[]>("/integrations/catalog") });
  if (isLoading) return <Spinner />;
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {data?.map((i) => (
        <Card key={i.key} className="flex flex-col p-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="text-xs text-muted">{i.category}</div>
              <h3 className="font-semibold">{i.name}</h3>
            </div>
            <Badge className={STATUS_BADGE[i.status].cls}>{STATUS_BADGE[i.status].label(i)}</Badge>
          </div>
          <p className="mt-2 flex-1 text-sm text-muted">{i.description}</p>
          {i.status === "pending" && i.missing?.length ? <p className="mt-2 text-xs text-muted">Em falta no .env: {i.missing.join(", ")}</p> : null}
          {isAdmin && (i.key === "webhooks" || i.key === "rafael") && i.status !== "planned" && (
            <Link to="/webhooks" className="mt-3 text-sm font-medium text-brand hover:underline">Configurar webhooks →</Link>
          )}
          {isAdmin && (i.key === "google_ads_conversions" || i.key === "meta_capi") && (
            <Link to="/conversoes" className="mt-3 text-sm font-medium text-brand hover:underline">Configurar conversões →</Link>
          )}
          {["brevo", "mailchimp", "klaviyo"].includes(i.key) && hasModule("newsletters") && (
            <Link to="/newsletters" className="mt-3 text-sm font-medium text-brand hover:underline">Configurar newsletters →</Link>
          )}
          {isAdmin && i.key === "infinity" && hasModule("infinity") && (
            <Link to="/infinity-response" className="mt-3 text-sm font-medium text-brand hover:underline">Configurar Infinity Response →</Link>
          )}
          {(i.key === "google_calendar" || i.key === "outlook") && i.status !== "pending" && hasModule("tarefas") && (
            <Link to="/configuracoes" className="mt-3 text-sm font-medium text-brand hover:underline">Ligar o meu calendário →</Link>
          )}
        </Card>
      ))}
    </div>
  );
}

export default function IntegrationsPage() {
  const { isAdmin, hasModule } = useSession();
  const result = useOAuthReturn();
  return (
    <div className="space-y-6">
      <PageHeader title="Integrações" subtitle="Ligações diretas às APIs oficiais (OAuth por cliente). Os dados vêm das plataformas, sem intermediários." />
      <OAuthResult result={result} />
      {isAdmin && hasModule("marketing") && (
        <section>
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-muted">Ligações diretas da empresa</h2>
          <DirectConnections />
        </section>
      )}
      <section>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-muted">Catálogo de integrações</h2>
        <Catalog />
      </section>
    </div>
  );
}
