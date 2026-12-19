import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, BarChart3, Copy, Eye, FileDown, FileSpreadsheet, FileText, ImagePlus, LayoutList, MessageSquareText, Plus, Save, Table2, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { ReportView } from "@/components/bi/ReportView";
import { Badge, Button, Card, Empty, Field, Input, Menu, MenuContent, MenuItem, MenuTrigger, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { api, apiDownload, ApiError } from "@/lib/api";
import { LEAD_STATUS, SOURCE_LABELS, fmtDateTime, label } from "@/lib/format";
import { useFacets, useLeadFacets, usePipelines } from "@/lib/hooks";
import { PERIOD_LABELS } from "@/lib/periods";
import type { ReportBlock, ReportCatalog, ReportConfig, ReportResult, ReportTemplate } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

const NEW_CONFIG: ReportConfig = {
  period: { preset: "prev_month" },
  compare: "previous",
  filters: {},
  blocks: [
    { type: "kpis", title: "Resultados comerciais", keys: ["new_leads", "qualified_leads", "meetings", "won_deals", "conversion_rate", "revenue"] },
    { type: "chart", chart: "leads_daily" },
  ],
};
const MAX_LOGO = 300 * 1024;

function BlockEditor({ b, catalog, onChange }: { b: ReportBlock; catalog: ReportCatalog; onChange: (b: ReportBlock) => void }) {
  const groups = useMemo(() => {
    const g: Record<string, ReportCatalog["kpis"]> = {};
    catalog.kpis.forEach((k) => (g[k.group] ??= []).push(k));
    return g;
  }, [catalog]);
  return (
    <div className="space-y-2">
      <Input placeholder="Título do bloco (opcional)" value={b.title ?? ""} maxLength={160} onChange={(e) => onChange({ ...b, title: e.target.value })} />
      {b.type === "kpis" && (
        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(groups).map(([g, items]) => (
            <fieldset key={g}>
              <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">{g}</legend>
              <div className="space-y-0.5">
                {items.map((k) => (
                  <label key={k.key} className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="accent-[#FF6600]"
                      checked={b.keys.includes(k.key)}
                      onChange={(e) => onChange({ ...b, keys: e.target.checked ? [...b.keys, k.key] : b.keys.filter((x) => x !== k.key) })}
                    />
                    {k.label}
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
        </div>
      )}
      {b.type === "chart" && (
        <Select value={b.chart} onChange={(e) => onChange({ ...b, chart: e.target.value })} aria-label="Gráfico">
          {catalog.charts.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
        </Select>
      )}
      {b.type === "table" && (
        <Select value={b.table} onChange={(e) => onChange({ ...b, table: e.target.value })} aria-label="Tabela">
          {catalog.tables.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
        </Select>
      )}
      {b.type === "text" && <Textarea rows={4} placeholder="Comentário ou análise (aparece no relatório)" value={b.text} maxLength={5000} onChange={(e) => onChange({ ...b, text: e.target.value })} />}
    </div>
  );
}

const BLOCK_ICON = { kpis: LayoutList, chart: BarChart3, table: Table2, text: MessageSquareText } as const;
const BLOCK_NAME = { kpis: "Indicadores", chart: "Gráfico", table: "Tabela", text: "Comentário" } as const;

function ReportsInner() {
  const { tenantId, isStaff, isAdmin, canWrite, me } = useSession();
  const qc = useQueryClient();
  const { data: catalog } = useQuery({ queryKey: ["report-catalog"], queryFn: () => api<ReportCatalog>("/reports/catalog"), staleTime: Infinity });
  const { data: templates, isLoading } = useQuery({ queryKey: ["report-templates", tenantId], queryFn: () => api<ReportTemplate[]>("/reports/templates") });
  const { data: clients } = useQuery({ queryKey: ["report-clients"], queryFn: () => api<{ id: string; name: string }[]>("/reports/clients"), enabled: isStaff });
  const { data: facets } = useFacets();
  const { data: leadFacets } = useLeadFacets();
  const { data: pipelines } = usePipelines();

  const [current, setCurrent] = useState<ReportTemplate | null>(null);
  const [name, setName] = useState("Relatório de desempenho");
  const [description, setDescription] = useState("");
  const [config, setConfig] = useState<ReportConfig>(NEW_CONFIG);
  const [logo, setLogo] = useState<string | null>(null);
  const [selClients, setSelClients] = useState<string[]>([]);
  const [result, setResult] = useState<ReportResult | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => setSelClients(tenantId ? [tenantId] : []), [tenantId]);

  const load = (t: ReportTemplate | null) => {
    setCurrent(t);
    setName(t?.name ?? "Relatório de desempenho");
    setDescription(t?.description ?? "");
    setConfig(t ? { ...NEW_CONFIG, ...t.config, filters: t.config.filters ?? {} } : NEW_CONFIG);
    setLogo(t?.logo ?? null);
    setResult(null);
  };

  const multi = selClients.length > 1;
  const body = () => ({
    name,
    config: { ...config, filters: Object.fromEntries(Object.entries(config.filters).filter(([k, v]) => v && !(multi && (k === "owner_id" || k === "pipeline_id")))) },
    tenant_ids: isStaff && selClients.length ? selClients : undefined,
    template_id: current?.id,
  });
  const valid = config.blocks.length > 0 && config.blocks.every((b) => (b.type === "kpis" ? b.keys.length > 0 : b.type === "text" ? b.text.trim().length > 0 : true))
    && (config.period.preset !== "custom" || (!!config.period.from && !!config.period.to && config.period.from <= config.period.to));

  const run = useMutation({
    mutationFn: () => api<ReportResult>("/reports/run", { method: "POST", body: body() }),
    onSuccess: setResult,
    onError: (e: ApiError) => toast.error(e.message),
  });
  const exp = useMutation({
    mutationFn: (format: "pdf" | "xlsx" | "csv") => apiDownload("/reports/export", { format }, body()),
    onError: (e: ApiError) => toast.error(e.message),
  });
  const save = useMutation({
    mutationFn: (asNew: boolean) => {
      const payload = { name, description: description || null, config: body().config };
      if (current && !asNew) {
        return api<ReportTemplate>(`/reports/templates/${current.id}`, { method: "PATCH", body: { ...payload, ...(logo ? { logo: logo !== current.logo ? logo : undefined } : { clear_logo: true }) } });
      }
      return api<ReportTemplate>("/reports/templates", { method: "POST", body: { ...payload, logo } });
    },
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ["report-templates"] });
      setCurrent(t);
      toast.success("Template guardado.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/reports/templates/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-templates"] });
      load(null);
      toast.success("Template eliminado.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const duplicate = useMutation({
    mutationFn: (id: string) => api<ReportTemplate>(`/reports/templates/${id}/duplicate`, { method: "POST" }),
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ["report-templates"] });
      load(t);
      toast.success("Template duplicado.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });

  const onLogo = (f: File | undefined) => {
    if (!f) return;
    if (!["image/png", "image/jpeg"].includes(f.type)) return toast.error("O logótipo tem de ser PNG ou JPEG.");
    if (f.size > MAX_LOGO) return toast.error("O logótipo não pode exceder 300 KB.");
    const r = new FileReader();
    r.onload = () => setLogo(String(r.result));
    r.readAsDataURL(f);
  };

  const setBlock = (i: number, b: ReportBlock) => setConfig({ ...config, blocks: config.blocks.map((x, j) => (j === i ? b : x)) });
  const move = (i: number, d: -1 | 1) => {
    const bl = [...config.blocks];
    [bl[i], bl[i + d]] = [bl[i + d], bl[i]];
    setConfig({ ...config, blocks: bl });
  };
  const addBlock = (type: ReportBlock["type"]) => {
    const b: ReportBlock = type === "kpis" ? { type, keys: ["new_leads", "won_deals", "revenue"] } : type === "chart" ? { type, chart: "leads_by_source" } : type === "table" ? { type, table: "won_deals" } : { type, text: "" };
    setConfig({ ...config, blocks: [...config.blocks, b] });
  };
  const canEditCurrent = !current || isAdmin || current.created_by === me?.id;
  const setFilter = (k: string, v: string) => setConfig({ ...config, filters: { ...config.filters, [k]: v } });

  if (!catalog) return <Spinner />;
  return (
    <div>
      <PageHeader title="Relatórios" subtitle="Construtor de relatórios personalizados com indicadores, gráficos, tabelas e comentários. Exporte em PDF, Excel ou CSV." />
      <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
        <Card className="h-fit p-3">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Templates</h2>
            <Button size="sm" variant="ghost" onClick={() => load(null)}><Plus className="h-4 w-4" /> Novo</Button>
          </div>
          {isLoading ? <Spinner /> : !templates?.length ? (
            <p className="text-sm text-muted">Ainda não existem templates guardados.</p>
          ) : (
            <ul className="space-y-1">
              {templates.map((t) => (
                <li key={t.id}>
                  <button onClick={() => load(t)} className={cn("w-full rounded-lg px-2.5 py-2 text-left text-sm hover:bg-black/5 dark:hover:bg-white/10", current?.id === t.id && "bg-brand/10 font-medium")}>
                    <div className="truncate">{t.name}</div>
                    <div className="text-xs text-muted">{t.created_by_name ?? "—"}{t.is_demo && " · demo"}</div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="min-w-0 space-y-4">
          <Card className="space-y-4 p-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Nome do relatório"><Input value={name} maxLength={160} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label="Descrição (opcional)"><Input value={description} maxLength={500} onChange={(e) => setDescription(e.target.value)} /></Field>
              <Field label="Período">
                <Select value={config.period.preset} onChange={(e) => setConfig({ ...config, period: { ...config.period, preset: e.target.value } })}>
                  {Object.entries(PERIOD_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
              </Field>
              <Field label="Comparação">
                <Select value={config.compare} onChange={(e) => setConfig({ ...config, compare: e.target.value as ReportConfig["compare"] })}>
                  <option value="previous">Período anterior</option>
                  <option value="yoy">Período homólogo (ano anterior)</option>
                  <option value="none">Sem comparação</option>
                </Select>
              </Field>
              {config.period.preset === "custom" && (
                <>
                  <Field label="De"><Input type="date" value={config.period.from ?? ""} onChange={(e) => setConfig({ ...config, period: { ...config.period, from: e.target.value } })} /></Field>
                  <Field label="Até"><Input type="date" value={config.period.to ?? ""} onChange={(e) => setConfig({ ...config, period: { ...config.period, to: e.target.value } })} /></Field>
                </>
              )}
            </div>

            {isStaff && clients && clients.length > 1 && (
              <fieldset>
                <legend className="mb-1 text-sm font-medium">Clientes incluídos</legend>
                <p className="mb-2 text-xs text-muted">Cada cliente fica numa secção própria (uma página por cliente no PDF). Só aparecem os clientes a que tem acesso.</p>
                <div className="flex flex-wrap gap-2">
                  {clients.map((c) => (
                    <label key={c.id} className={cn("flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1 text-sm", selClients.includes(c.id) && "border-brand bg-brand/5")}>
                      <input type="checkbox" className="accent-[#FF6600]" checked={selClients.includes(c.id)} onChange={(e) => setSelClients(e.target.checked ? [...selClients, c.id] : selClients.filter((x) => x !== c.id))} />
                      {c.name}
                    </label>
                  ))}
                </div>
              </fieldset>
            )}

            <details className="rounded-lg border p-3">
              <summary className="cursor-pointer text-sm font-medium">Filtros {Object.values(config.filters).filter(Boolean).length > 0 && <Badge className="ml-1 bg-brand/15 text-brand-600">{Object.values(config.filters).filter(Boolean).length}</Badge>}</summary>
              <div className="mt-3 grid gap-2 sm:grid-cols-3">
                <Select value={config.filters.source ?? ""} onChange={(e) => setFilter("source", e.target.value)} aria-label="Origem">
                  <option value="">Todas as origens</option>
                  {leadFacets?.sources.map((s) => <option key={s} value={s}>{label(SOURCE_LABELS, s)}</option>)}
                </Select>
                <Select value={config.filters.campaign ?? ""} onChange={(e) => setFilter("campaign", e.target.value)} aria-label="Campanha">
                  <option value="">Todas as campanhas</option>
                  {facets?.campaigns.map((s) => <option key={s} value={s}>{s}</option>)}
                </Select>
                <Select value={config.filters.platform ?? ""} onChange={(e) => setFilter("platform", e.target.value)} aria-label="Plataforma">
                  <option value="">Todas as plataformas</option>
                  {facets?.platforms.map((s) => <option key={s} value={s}>{label(SOURCE_LABELS, s)}</option>)}
                </Select>
                <Select value={config.filters.status ?? ""} onChange={(e) => setFilter("status", e.target.value)} aria-label="Estado da lead">
                  <option value="">Todos os estados da lead</option>
                  {Object.entries(LEAD_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </Select>
                <Select value={config.filters.owner_id ?? ""} disabled={multi} onChange={(e) => setFilter("owner_id", e.target.value)} aria-label="Comercial">
                  <option value="">Todos os comerciais</option>
                  {facets?.owners.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </Select>
                <Select value={config.filters.pipeline_id ?? ""} disabled={multi} onChange={(e) => setFilter("pipeline_id", e.target.value)} aria-label="Funil">
                  <option value="">Todos os funis</option>
                  {pipelines?.filter((p) => !p.archived).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </div>
              {multi && <p className="mt-2 text-xs text-muted">Com vários clientes, os filtros de comercial e de funil não se aplicam.</p>}
            </details>

            <div>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-sm font-medium">Blocos do relatório</h3>
                <Menu>
                  <MenuTrigger asChild><Button size="sm" variant="secondary"><Plus className="h-4 w-4" /> Adicionar bloco</Button></MenuTrigger>
                  <MenuContent>
                    {(Object.keys(BLOCK_NAME) as ReportBlock["type"][]).map((t) => {
                      const I = BLOCK_ICON[t];
                      return <MenuItem key={t} onSelect={() => addBlock(t)}><I className="h-4 w-4" /> {BLOCK_NAME[t]}</MenuItem>;
                    })}
                  </MenuContent>
                </Menu>
              </div>
              {config.blocks.length === 0 && <p className="text-sm text-muted">Adicione pelo menos um bloco.</p>}
              <ol className="space-y-2">
                {config.blocks.map((b, i) => {
                  const I = BLOCK_ICON[b.type];
                  return (
                    <li key={i} className="rounded-xl border p-3">
                      <div className="mb-2 flex items-center gap-2">
                        <I className="h-4 w-4 text-brand" />
                        <span className="text-sm font-medium">{BLOCK_NAME[b.type]}</span>
                        <div className="ml-auto flex gap-1">
                          <Button size="icon" variant="ghost" className="h-7 w-7" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Subir bloco"><ArrowUp className="h-4 w-4" /></Button>
                          <Button size="icon" variant="ghost" className="h-7 w-7" disabled={i === config.blocks.length - 1} onClick={() => move(i, 1)} aria-label="Descer bloco"><ArrowDown className="h-4 w-4" /></Button>
                          <Button size="icon" variant="ghost" className="h-7 w-7 text-red-600" onClick={() => setConfig({ ...config, blocks: config.blocks.filter((_, j) => j !== i) })} aria-label="Remover bloco"><X className="h-4 w-4" /></Button>
                        </div>
                      </div>
                      <BlockEditor b={b} catalog={catalog} onChange={(nb) => setBlock(i, nb)} />
                    </li>
                  );
                })}
              </ol>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <input ref={fileRef} type="file" accept="image/png,image/jpeg" className="hidden" onChange={(e) => { onLogo(e.target.files?.[0]); e.target.value = ""; }} />
              {logo ? (
                <div className="flex items-center gap-2 rounded-lg border p-1.5">
                  <img src={logo} alt="Logótipo do relatório" className="h-8 max-w-32 object-contain" />
                  <Button size="sm" variant="ghost" onClick={() => setLogo(null)}>Remover logótipo</Button>
                </div>
              ) : (
                <Button size="sm" variant="secondary" onClick={() => fileRef.current?.click()}><ImagePlus className="h-4 w-4" /> Adicionar logótipo</Button>
              )}
              <span className="text-xs text-muted">PNG ou JPEG até 300 KB. O logótipo é guardado com o template e aparece no PDF.</span>
            </div>
            {current?.updated_at && <p className="text-xs text-muted">Template atualizado em {fmtDateTime(current.updated_at)}.</p>}

            <div className="flex flex-wrap gap-2 border-t pt-3">
              <Button onClick={() => run.mutate()} loading={run.isPending} disabled={!valid}><Eye className="h-4 w-4" /> Pré-visualizar</Button>
              <Button variant="secondary" onClick={() => exp.mutate("pdf")} disabled={!valid || exp.isPending}><FileDown className="h-4 w-4" /> PDF</Button>
              <Button variant="secondary" onClick={() => exp.mutate("xlsx")} disabled={!valid || exp.isPending}><FileSpreadsheet className="h-4 w-4" /> Excel</Button>
              <Button variant="secondary" onClick={() => exp.mutate("csv")} disabled={!valid || exp.isPending}><FileText className="h-4 w-4" /> CSV</Button>
              {canWrite && (
                <div className="ml-auto flex flex-wrap gap-2">
                  {current && canEditCurrent && <Button variant="ghost" className="text-red-600" onClick={() => remove.mutate(current.id)} loading={remove.isPending}><Trash2 className="h-4 w-4" /> Eliminar</Button>}
                  {current && <Button variant="ghost" onClick={() => duplicate.mutate(current.id)} loading={duplicate.isPending}><Copy className="h-4 w-4" /> Duplicar</Button>}
                  {current && canEditCurrent && <Button variant="secondary" onClick={() => save.mutate(false)} loading={save.isPending} disabled={!valid || !name.trim()}><Save className="h-4 w-4" /> Guardar alterações</Button>}
                  <Button variant={current ? "ghost" : "secondary"} onClick={() => save.mutate(true)} loading={save.isPending} disabled={!valid || !name.trim()}><Save className="h-4 w-4" /> {current ? "Guardar como novo" : "Guardar template"}</Button>
                </div>
              )}
            </div>
            <p className="text-xs text-muted">O envio agendado de relatórios por email fica disponível com os workers e o envio autorizado de emails (Fase 8).</p>
          </Card>

          {run.isPending ? <Spinner /> : result ? <ReportView report={result} catalog={catalog} logo={logo} /> : (
            <Card><Empty title="Pré-visualização" icon={<Eye className="h-8 w-8" />}>Configure o relatório e clique em "Pré-visualizar" para ver os resultados com os dados atuais.</Empty></Card>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ReportsPage() {
  return (
    <RequireTenant>
      <ReportsInner />
    </RequireTenant>
  );
}
