import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { ArrowDownRight, ArrowUpRight, Info } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, Empty } from "@/components/ui";
import { AgendaWidget, GoalsWidget } from "./extraWidgets";
import { SOURCE_LABELS, CHANNEL_LABELS, fmtDate, fmtEUR, fmtNum, fmtPct, label } from "@/lib/format";
import { cn } from "@/lib/utils";

export const PALETTE = ["#FF6600", "#8B8F98", "#F59E0B", "#16A34A", "#A855F7", "#14B8A6", "#DC2626", "#EAB308", "#64748B", "#F97316"];

export interface Kpis {
  total_leads: number;
  new_leads: number;
  contacted_leads: number;
  to_contact_leads: number;
  qualified_leads: number;
  lost_leads: number;
  meetings: number;
  meetings_held?: number;
  tasks_overdue?: number;
  proposals: number;
  won_deals: number;
  lost_deals: number;
  conversion_rate: number | null;
  avg_response_hours: number | null;
  avg_deal_value: number | null;
  revenue: number;
  pipeline_value: number;
  forecast: number;
  marketing: null | Record<string, number | null>;
}
export interface Summary {
  period: { from: string; to: string };
  kpis: Kpis;
  compare?: { from: string; to: string; kpis: Kpis; delta_pct: Record<string, number | null> & { marketing?: Record<string, number | null> } };
}
export interface Charts {
  leads_daily: { date: string; leads: number }[];
  leads_by_source: { name: string; value: number }[];
  leads_by_campaign: { name: string; value: number }[];
  leads_by_channel: { name: string; value: number }[];
  sales_monthly: { month: string; deals: number; revenue: number }[];
  spend_vs_revenue: { date: string; spend: number; revenue: number }[];
  funnel: { stage: string; color: string; count: number; value: number }[];
  by_owner: { owner: string; won: number; lost: number; revenue: number; open: number; conversion_rate: number | null }[];
  platform_comparison: { platform: string; spend: number; clicks: number; conversions: number; ctr: number | null; cpc: number | null }[];
  opps_distribution?: { name: string; count: number; value: number }[];
}
export interface WidgetCtx {
  summary?: Summary;
  charts?: Charts;
  drill: (path: string, params?: Record<string, string>) => void;
}

const PLATFORM_LABELS: Record<string, string> = { google_ads: "Google Ads", meta_ads: "Meta Ads", linkedin_ads: "LinkedIn Ads" };
// Indicadores em que descer é bom.
const LOWER_IS_BETTER = new Set(["avg_response_hours", "lost_deals", "lost_leads", "cpl", "cpa", "cpc", "cpm", "cac", "to_contact_leads"]);

function Delta({ k, v }: { k: string; v: number | null | undefined }) {
  if (v === null || v === undefined || !isFinite(v)) return <span className="text-xs text-muted">sem comparação</span>;
  const up = v >= 0;
  const good = LOWER_IS_BETTER.has(k) ? !up : up;
  return (
    <span className={cn("inline-flex items-center text-xs font-medium", Math.abs(v) < 0.05 ? "text-muted" : good ? "text-green-600" : "text-red-600")}>
      {up ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}
      {fmtPct(Math.abs(v))}
    </span>
  );
}

function Kpi({ title, value, k, delta, onClick, hint }: { title: string; value: string; k: string; delta?: number | null; onClick?: () => void; hint?: string }) {
  const Comp = onClick ? "button" : "div";
  return (
    <Comp onClick={onClick} className={cn("rounded-xl border surface p-3 text-left transition", onClick && "hover:border-brand hover:shadow-sm")} title={hint}>
      <div className="flex items-center gap-1 text-xs text-muted">{title}{hint && <Info className="h-3 w-3" />}</div>
      <div className="mt-1 text-xl font-semibold tracking-tight">{value}</div>
      <Delta k={k} v={delta} />
    </Comp>
  );
}

function WidgetFrame({ title, children, note }: { title: string; children: ReactNode; note?: string }) {
  return (
    <Card className="flex h-full flex-col p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {note && <span className="text-[11px] text-muted">{note}</span>}
      </div>
      <div className="min-h-0 flex-1">{children}</div>
    </Card>
  );
}

const tooltipStyle = { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, fontSize: 12, color: "var(--text)" };
const axis = { stroke: "var(--muted)", fontSize: 11, tickLine: false, axisLine: false } as const;

function NoMarketing() {
  return (
    <Empty title="Sem dados de marketing">
      Ainda não existem dados de plataformas publicitárias para este período. Ficam disponíveis quando as integrações Google Ads e Meta Ads forem ligadas (Fase 5).
    </Empty>
  );
}

function CommercialKpis({ summary, drill }: WidgetCtx) {
  if (!summary) return null;
  const k = summary.kpis;
  const d = summary.compare?.delta_pct ?? {};
  const range = { de: summary.period.from, ate: summary.period.to };
  return (
    <WidgetFrame title="Indicadores comerciais" note={summary.compare ? `vs ${fmtDate(summary.compare.from)} – ${fmtDate(summary.compare.to)}` : undefined}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        <Kpi title="Total de leads" k="total_leads" value={fmtNum(k.total_leads)} onClick={() => drill("/leads")} hint="Todas as leads, sem limite de datas" />
        <Kpi title="Novas leads" k="new_leads" value={fmtNum(k.new_leads)} delta={d.new_leads} onClick={() => drill("/leads", range)} />
        <Kpi title="Contactadas" k="contacted_leads" value={fmtNum(k.contacted_leads)} delta={d.contacted_leads} onClick={() => drill("/leads", { ...range, status: "contactada" })} />
        <Kpi title="Por contactar" k="to_contact_leads" value={fmtNum(k.to_contact_leads)} delta={d.to_contact_leads} onClick={() => drill("/leads", { ...range, to_contact: "1" })} />
        <Kpi title="Qualificadas" k="qualified_leads" value={fmtNum(k.qualified_leads)} delta={d.qualified_leads} onClick={() => drill("/leads", { ...range, status: "qualificada" })} />
        <Kpi title="Leads perdidas" k="lost_leads" value={fmtNum(k.lost_leads)} delta={d.lost_leads} onClick={() => drill("/leads", { ...range, status: "perdida" })} />
        <Kpi title="Reuniões agendadas" k="meetings" value={fmtNum(k.meetings)} delta={d.meetings} onClick={() => drill("/calendario")} hint="Reuniões criadas no período (exclui canceladas)" />
        <Kpi title="Reuniões realizadas" k="meetings_held" value={fmtNum(k.meetings_held ?? 0)} delta={d.meetings_held} onClick={() => drill("/calendario")} hint="Reuniões do período marcadas como realizadas" />
        <Kpi title="Propostas enviadas" k="proposals" value={fmtNum(k.proposals)} delta={d.proposals} hint="Oportunidades que entraram numa fase com o marco 'Proposta enviada'" />
        <Kpi title="Negócios ganhos" k="won_deals" value={fmtNum(k.won_deals)} delta={d.won_deals} onClick={() => drill("/oportunidades", { status: "won", de: range.de, ate: range.ate })} />
        <Kpi title="Negócios perdidos" k="lost_deals" value={fmtNum(k.lost_deals)} delta={d.lost_deals} onClick={() => drill("/oportunidades", { status: "lost", de: range.de, ate: range.ate })} />
        <Kpi title="Taxa de conversão" k="conversion_rate" value={fmtPct(k.conversion_rate)} delta={d.conversion_rate} hint="Ganhos / (ganhos + perdidos) no período × 100" />
        <Kpi title="Tempo médio de resposta" k="avg_response_hours" value={k.avg_response_hours === null ? "—" : `${k.avg_response_hours} h`} delta={d.avg_response_hours} />
        <Kpi title="Valor médio por negócio" k="avg_deal_value" value={fmtEUR(k.avg_deal_value)} delta={d.avg_deal_value} />
        <Kpi title="Receita comercial" k="revenue" value={fmtEUR(k.revenue)} delta={d.revenue} onClick={() => drill("/oportunidades", { status: "won", de: range.de, ate: range.ate })} />
        <Kpi title="Valor do pipeline" k="pipeline_value" value={fmtEUR(k.pipeline_value)} onClick={() => drill("/oportunidades", { status: "open" })} hint="Soma das oportunidades em aberto (atual)" />
        <Kpi title="Previsão de vendas" k="forecast" value={fmtEUR(k.forecast)} onClick={() => drill("/oportunidades", { status: "open" })} hint="Valor × probabilidade de cada fase (atual)" />
        <Kpi title="Tarefas em atraso" k="tasks_overdue" value={fmtNum(k.tasks_overdue ?? 0)} onClick={() => drill("/tarefas", { vista: "overdue" })} hint="Tarefas pendentes com data limite ultrapassada (atual)" />
      </div>
    </WidgetFrame>
  );
}

function MarketingKpis({ summary }: WidgetCtx) {
  const mk = summary?.kpis.marketing;
  const d = summary?.compare?.delta_pct.marketing ?? {};
  return (
    <WidgetFrame title="Indicadores de marketing" note="Plataforma = declarado pelas plataformas · CRM = registado no CRM">
      {!mk ? (
        <NoMarketing />
      ) : (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
          <Kpi title="Investimento" k="spend" value={fmtEUR(mk.spend)} delta={d.spend} />
          <Kpi title="Impressões" k="impressions" value={fmtNum(mk.impressions)} delta={d.impressions} />
          <Kpi title="Cliques" k="clicks" value={fmtNum(mk.clicks)} delta={d.clicks} />
          <Kpi title="CTR" k="ctr" value={fmtPct(mk.ctr, 2)} delta={d.ctr} />
          <Kpi title="CPC" k="cpc" value={fmtEUR(mk.cpc, true)} delta={d.cpc} />
          <Kpi title="CPM" k="cpm" value={fmtEUR(mk.cpm, true)} delta={d.cpm} />
          <Kpi title="Conversões (plataforma)" k="platform_conversions" value={fmtNum(Math.round(mk.platform_conversions ?? 0))} delta={d.platform_conversions} hint="Declaradas pelas plataformas; podem estar duplicadas entre plataformas" />
          <Kpi title="ROAS (plataforma)" k="platform_roas" value={mk.platform_roas === null ? "—" : `${mk.platform_roas.toFixed(2).replace(".", ",")}x`} delta={d.platform_roas} />
          <Kpi title="Leads pagas (CRM)" k="crm_paid_leads" value={fmtNum(mk.crm_paid_leads)} delta={d.crm_paid_leads} />
          <Kpi title="Custo por lead" k="cpl" value={fmtEUR(mk.cpl, true)} delta={d.cpl} hint="CPL = Investimento / Leads atribuídas (CRM)" />
          <Kpi title="Custo por aquisição" k="cpa" value={fmtEUR(mk.cpa)} delta={d.cpa} hint="CPA = Investimento / Negócios ganhos atribuídos a campanhas pagas" />
          <Kpi title="Receita atribuída (CRM)" k="attributed_revenue" value={fmtEUR(mk.attributed_revenue)} delta={d.attributed_revenue} />
          <Kpi title="ROAS (CRM)" k="roas" value={mk.roas === null ? "—" : `${mk.roas.toFixed(2).replace(".", ",")}x`} delta={d.roas} hint="Receita atribuída registada no CRM / Investimento" />
          <Kpi title="CAC" k="cac" value={fmtEUR(mk.cac)} delta={d.cac} hint="Custos de aquisição / Novos clientes no período" />
        </div>
      )}
    </WidgetFrame>
  );
}

function LeadsDaily({ charts }: WidgetCtx) {
  return (
    <WidgetFrame title="Evolução diária de leads">
      <ResponsiveContainer width="100%" height={240}>
        <AreaChart data={charts?.leads_daily ?? []}>
          <defs>
            <linearGradient id="gLeads" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#FF6600" stopOpacity={0.35} />
              <stop offset="100%" stopColor="#FF6600" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="date" {...axis} tickFormatter={(v) => fmtDate(v).slice(0, 5)} minTickGap={20} />
          <YAxis {...axis} allowDecimals={false} width={30} />
          <Tooltip contentStyle={tooltipStyle} labelFormatter={(v) => fmtDate(String(v))} formatter={(v) => [v, "Leads"]} />
          <Area type="monotone" dataKey="leads" stroke="#FF6600" strokeWidth={2} fill="url(#gLeads)" />
        </AreaChart>
      </ResponsiveContainer>
    </WidgetFrame>
  );
}

function SalesMonthly({ charts }: WidgetCtx) {
  return (
    <WidgetFrame title="Evolução mensal de vendas" note="Últimos 12 meses">
      {charts?.sales_monthly.length ? (
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={charts.sales_monthly}>
            <CartesianGrid stroke="var(--border)" vertical={false} />
            <XAxis dataKey="month" {...axis} tickFormatter={(v: string) => `${v.slice(5)}/${v.slice(2, 4)}`} />
            <YAxis {...axis} width={60} tickFormatter={(v) => fmtEUR(v)} />
            <Tooltip contentStyle={tooltipStyle} formatter={(v, n) => (n === "revenue" ? [fmtEUR(Number(v)), "Receita"] : [v, "Negócios"])} />
            <Bar dataKey="revenue" fill="#FF6600" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      ) : (
        <Empty title="Sem negócios ganhos" />
      )}
    </WidgetFrame>
  );
}

function SpendRevenue({ charts }: WidgetCtx) {
  return (
    <WidgetFrame title="Investimento versus receita" note="Investimento: plataformas · Receita: CRM">
      {!charts?.spend_vs_revenue.length ? (
        <NoMarketing />
      ) : (
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={charts.spend_vs_revenue}>
            <CartesianGrid stroke="var(--border)" vertical={false} />
            <XAxis dataKey="date" {...axis} tickFormatter={(v) => fmtDate(v).slice(0, 5)} minTickGap={20} />
            <YAxis {...axis} width={60} tickFormatter={(v) => fmtEUR(v)} />
            <Tooltip contentStyle={tooltipStyle} labelFormatter={(v) => fmtDate(String(v))} formatter={(v, n) => [fmtEUR(Number(v)), n === "spend" ? "Investimento" : "Receita"]} />
            <Legend formatter={(v) => (v === "spend" ? "Investimento" : "Receita")} />
            <Line type="monotone" dataKey="spend" stroke="#8B8F98" dot={false} strokeWidth={2} />
            <Line type="monotone" dataKey="revenue" stroke="#FF6600" dot={false} strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </WidgetFrame>
  );
}

function Donut({ data, title, map, onPick, valueFmt }: { data: { name: string; value: number }[]; title: string; map?: Record<string, string>; onPick?: (name: string) => void; valueFmt?: (v: number) => string }) {
  const rows = data.map((d) => ({ ...d, label: map ? label(map, d.name) : d.name }));
  return (
    <WidgetFrame title={title}>
      {!rows.length ? (
        <Empty title="Sem dados no período" />
      ) : (
        <div className="flex flex-col items-center gap-3 sm:flex-row">
          <ResponsiveContainer width="100%" height={200} className="max-w-[220px]">
            <PieChart>
              <Pie data={rows} dataKey="value" nameKey="label" innerRadius={55} outerRadius={85} paddingAngle={2} onClick={(e) => onPick?.((e as unknown as { name: string }).name)}>
                {rows.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} className={onPick ? "cursor-pointer" : ""} />)}
              </Pie>
              <Tooltip contentStyle={tooltipStyle} formatter={valueFmt ? (v) => valueFmt(Number(v)) : undefined} />
            </PieChart>
          </ResponsiveContainer>
          <ul className="w-full space-y-1 text-sm">
            {rows.map((r, i) => (
              <li key={r.name}>
                <button disabled={!onPick} onClick={() => onPick?.(r.name)} className="flex w-full items-center gap-2 rounded px-1 text-left enabled:hover:bg-black/5 dark:enabled:hover:bg-white/10">
                  <span className="h-2.5 w-2.5 rounded-sm" style={{ background: PALETTE[i % PALETTE.length] }} />
                  <span className="truncate">{r.label}</span>
                  <span className="ml-auto font-medium">{valueFmt ? valueFmt(r.value) : r.value}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </WidgetFrame>
  );
}

function Funnel({ charts }: WidgetCtx) {
  const nav = useNavigate();
  const max = Math.max(1, ...(charts?.funnel.map((f) => f.count) ?? [1]));
  return (
    <WidgetFrame title="Funil de conversão" note="Oportunidades atuais por fase">
      {!charts?.funnel.length ? (
        <Empty title="Selecione uma empresa para ver o funil" />
      ) : (
        <div className="space-y-1.5">
          {charts.funnel.map((f) => (
            <button key={f.stage} onClick={() => nav("/funil")} className="flex w-full items-center gap-2 text-left text-sm">
              <span className="w-36 shrink-0 truncate text-muted">{f.stage}</span>
              <span className="relative h-6 flex-1 overflow-hidden rounded-md bg-black/5 dark:bg-white/5">
                <span className="absolute inset-y-0 left-0 rounded-md" style={{ width: `${(f.count / max) * 100}%`, background: f.color }} />
              </span>
              <span className="w-8 text-right font-medium">{f.count}</span>
              <span className="w-20 text-right text-xs text-muted">{fmtEUR(f.value)}</span>
            </button>
          ))}
        </div>
      )}
    </WidgetFrame>
  );
}

function ByOwner({ charts }: WidgetCtx) {
  return (
    <WidgetFrame title="Performance por comercial">
      {!charts?.by_owner.length ? (
        <Empty title="Sem dados" />
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted">
            <tr><th className="py-1">Comercial</th><th className="text-right">Em aberto</th><th className="text-right">Ganhos</th><th className="text-right">Perdidos</th><th className="text-right">Conversão</th><th className="text-right">Receita</th></tr>
          </thead>
          <tbody>
            {charts.by_owner.map((r) => (
              <tr key={r.owner} className="border-t">
                <td className="py-1.5">{r.owner}</td>
                <td className="text-right">{r.open}</td>
                <td className="text-right">{r.won}</td>
                <td className="text-right">{r.lost}</td>
                <td className="text-right">{fmtPct(r.conversion_rate)}</td>
                <td className="text-right font-medium">{fmtEUR(r.revenue)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </WidgetFrame>
  );
}

function Platforms({ charts }: WidgetCtx) {
  return (
    <WidgetFrame title="Comparação entre plataformas" note="Dados declarados pelas plataformas">
      {!charts?.platform_comparison.length ? (
        <NoMarketing />
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted">
            <tr><th className="py-1">Plataforma</th><th className="text-right">Investimento</th><th className="text-right">Cliques</th><th className="text-right">CTR</th><th className="text-right">CPC</th><th className="text-right">Conversões</th></tr>
          </thead>
          <tbody>
            {charts.platform_comparison.map((p) => (
              <tr key={p.platform} className="border-t">
                <td className="py-1.5">{PLATFORM_LABELS[p.platform] ?? p.platform}</td>
                <td className="text-right">{fmtEUR(p.spend)}</td>
                <td className="text-right">{fmtNum(p.clicks)}</td>
                <td className="text-right">{fmtPct(p.ctr, 2)}</td>
                <td className="text-right">{fmtEUR(p.cpc, true)}</td>
                <td className="text-right">{fmtNum(Math.round(p.conversions))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </WidgetFrame>
  );
}

function OppsDistribution({ charts, drill }: WidgetCtx) {
  const rows = (charts?.opps_distribution ?? []).map((r) => ({ name: r.name, value: r.value, count: r.count }));
  return (
    <Donut
      title="Distribuição de oportunidades em aberto (valor)"
      data={rows}
      map={SOURCE_LABELS}
      valueFmt={(v) => fmtEUR(v)}
      onPick={(n) => drill("/oportunidades", { status: "open", source: n === "Sem informação" ? "" : n })}
    />
  );
}

export interface WidgetDef {
  title: string;
  defaultW: 1 | 2 | 3;
  render: (ctx: WidgetCtx) => ReactNode;
}

export const WIDGETS: Record<string, WidgetDef> = {
  kpis_commercial: { title: "Indicadores comerciais", defaultW: 3, render: (c) => <CommercialKpis {...c} /> },
  kpis_marketing: { title: "Indicadores de marketing", defaultW: 3, render: (c) => <MarketingKpis {...c} /> },
  leads_daily: { title: "Evolução diária de leads", defaultW: 2, render: (c) => <LeadsDaily {...c} /> },
  leads_source: { title: "Leads por origem", defaultW: 1, render: (c) => <Donut title="Leads por origem" data={c.charts?.leads_by_source ?? []} map={SOURCE_LABELS} onPick={(n) => c.drill("/leads", { source: n, de: c.summary?.period.from ?? "", ate: c.summary?.period.to ?? "" })} /> },
  leads_campaign: { title: "Leads por campanha", defaultW: 1, render: (c) => <Donut title="Leads por campanha" data={c.charts?.leads_by_campaign ?? []} onPick={(n) => n !== "Sem informação" && c.drill("/leads", { campaign: n, de: c.summary?.period.from ?? "", ate: c.summary?.period.to ?? "" })} /> },
  leads_channel: { title: "Leads por canal", defaultW: 1, render: (c) => <Donut title="Leads por canal" data={c.charts?.leads_by_channel ?? []} map={CHANNEL_LABELS} onPick={(n) => c.drill("/leads", { channel: n, de: c.summary?.period.from ?? "", ate: c.summary?.period.to ?? "" })} /> },
  sales_monthly: { title: "Evolução mensal de vendas", defaultW: 1, render: (c) => <SalesMonthly {...c} /> },
  spend_revenue: { title: "Investimento versus receita", defaultW: 2, render: (c) => <SpendRevenue {...c} /> },
  funnel: { title: "Funil de conversão", defaultW: 1, render: (c) => <Funnel {...c} /> },
  by_owner: { title: "Performance por comercial", defaultW: 2, render: (c) => <ByOwner {...c} /> },
  platforms: { title: "Comparação entre plataformas", defaultW: 1, render: (c) => <Platforms {...c} /> },
  opps_distribution: { title: "Distribuição de oportunidades", defaultW: 1, render: (c) => <OppsDistribution {...c} /> },
  goals: { title: "Objetivos", defaultW: 1, render: () => <GoalsWidget /> },
  agenda: { title: "Próximas reuniões e tarefas", defaultW: 1, render: () => <AgendaWidget /> },
};

/** Gráficos do construtor de relatórios → widgets do dashboard (mesma apresentação). */
export const REPORT_CHART_WIDGET: Record<string, string> = {
  leads_daily: "leads_daily",
  sales_monthly: "sales_monthly",
  spend_vs_revenue: "spend_revenue",
  leads_by_source: "leads_source",
  leads_by_campaign: "leads_campaign",
  leads_by_channel: "leads_channel",
  funnel: "funnel",
  by_owner: "by_owner",
  platform_comparison: "platforms",
  opps_distribution: "opps_distribution",
};

export const DEFAULT_LAYOUT = [
  { id: "kpis_commercial", w: 3 },
  { id: "leads_daily", w: 2 },
  { id: "leads_source", w: 1 },
  { id: "funnel", w: 1 },
  { id: "spend_revenue", w: 2 },
  { id: "kpis_marketing", w: 3 },
  { id: "sales_monthly", w: 1 },
  { id: "by_owner", w: 2 },
  { id: "leads_campaign", w: 1 },
  { id: "platforms", w: 2 },
];
