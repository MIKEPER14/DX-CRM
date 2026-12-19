import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { Card, Empty } from "@/components/ui";
import { REPORT_CHART_WIDGET, WIDGETS, type Charts, type Summary } from "@/components/dashboard/widgets";
import { ProgressBar } from "@/components/dashboard/extraWidgets";
import { SOURCE_LABELS, fmtDate, fmtDateTime, fmtEUR, fmtNum, fmtPct, label } from "@/lib/format";
import type { KpiFormat, ReportCatalog, ReportResult, ReportTenantResult } from "@/lib/types";
import { cn } from "@/lib/utils";

export function fmtKpi(v: unknown, f: KpiFormat): string {
  if (v === null || v === undefined || typeof v !== "number" || !isFinite(v)) return "—";
  switch (f) {
    case "int":
      return fmtNum(Math.round(v));
    case "eur":
      return fmtEUR(v, Math.abs(v) < 1000);
    case "pct":
      return fmtPct(v);
    case "hours":
      return `${v.toLocaleString("pt-PT", { maximumFractionDigits: 1 })} h`;
    case "ratio":
      return `${v.toLocaleString("pt-PT", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}x`;
    default:
      return v.toLocaleString("pt-PT", { maximumFractionDigits: 2 });
  }
}

const LOWER_IS_BETTER = new Set(["avg_response_hours", "lost_deals", "lost_leads", "to_contact_leads", "tasks_overdue", "marketing.cpl", "marketing.cpa", "marketing.cpc", "marketing.cpm", "marketing.cac"]);

function kv(obj: Record<string, unknown> | undefined, key: string): unknown {
  if (!obj) return undefined;
  if (key.startsWith("marketing.")) return (obj.marketing as Record<string, unknown> | null | undefined)?.[key.slice(10)];
  return obj[key];
}

function KpiGrid({ t, keys, catalog }: { t: ReportTenantResult; keys: string[]; catalog: ReportCatalog }) {
  const meta = Object.fromEntries(catalog.kpis.map((k) => [k.key, k]));
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
      {keys.map((k) => {
        const m = meta[k];
        const d = kv(t.compare?.delta_pct as Record<string, unknown> | undefined, k) as number | null | undefined;
        const prev = kv(t.compare?.kpis, k);
        const good = d === null || d === undefined ? null : LOWER_IS_BETTER.has(k) ? d <= 0 : d >= 0;
        return (
          <div key={k} className="rounded-xl border p-3">
            <div className="text-xs text-muted">{m?.label ?? k}</div>
            <div className="mt-1 text-lg font-semibold">{fmtKpi(kv(t.kpis, k), m?.format ?? "num")}</div>
            {t.compare && (
              <div className="mt-0.5 flex items-center gap-1 text-xs text-muted">
                <span>Antes: {fmtKpi(prev, m?.format ?? "num")}</span>
                {d !== null && d !== undefined && isFinite(d) && (
                  <span className={cn("ml-auto inline-flex items-center font-medium", Math.abs(d) < 0.05 ? "" : good ? "text-green-600" : "text-red-600")}>
                    {d >= 0 ? <ArrowUpRight className="h-3 w-3" /> : <ArrowDownRight className="h-3 w-3" />}
                    {fmtPct(Math.abs(d))}
                  </span>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

type Row = Record<string, unknown>;
const n = (v: unknown) => (typeof v === "number" ? v : null);

function DataTable({ head, rows }: { head: { label: string; right?: boolean }[]; rows: React.ReactNode[][] }) {
  if (!rows.length) return <p className="text-sm text-muted">Sem registos no período.</p>;
  return (
    <div className="overflow-x-auto rounded-xl border">
      <table className="w-full text-sm">
        <thead className="surface-2 text-left text-xs text-muted">
          <tr>{head.map((h) => <th key={h.label} className={cn("px-3 py-2", h.right && "text-right")}>{h.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t">
              {r.map((c, j) => <td key={j} className={cn("px-3 py-1.5", head[j]?.right && "text-right tabular-nums")}>{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReportTable({ kind, rows }: { kind: string; rows: Row[] }) {
  if (kind === "won_deals") {
    return <DataTable head={[{ label: "Oportunidade" }, { label: "Valor", right: true }, { label: "Fecho" }, { label: "Origem" }, { label: "Campanha" }, { label: "Responsável" }]}
      rows={rows.map((r) => [String(r.title), fmtEUR(n(r.value)), fmtDate(r.closed_at as string), label(SOURCE_LABELS, r.source as string), (r.campaign as string) ?? "—", (r.owner as string) ?? "—"])} />;
  }
  if (kind === "by_owner") {
    return <DataTable head={[{ label: "Comercial" }, { label: "Em aberto", right: true }, { label: "Ganhos", right: true }, { label: "Perdidos", right: true }, { label: "Conversão", right: true }, { label: "Receita", right: true }]}
      rows={rows.map((r) => [String(r.owner), fmtNum(n(r.open)), fmtNum(n(r.won)), fmtNum(n(r.lost)), fmtPct(n(r.conversion_rate)), fmtEUR(n(r.revenue))])} />;
  }
  if (kind === "profitability") {
    return <DataTable head={[{ label: "Origem" }, { label: "Campanha" }, { label: "Investimento", right: true }, { label: "Leads (CRM)", right: true }, { label: "Ganhos", right: true }, { label: "Receita", right: true }, { label: "CPL", right: true }, { label: "CPA", right: true }, { label: "ROAS", right: true }]}
      rows={rows.map((r) => [label(SOURCE_LABELS, r.source as string), (r.campaign as string) ?? "—", fmtEUR(n(r.spend), true), fmtNum(n(r.leads)), fmtNum(n(r.won)), fmtEUR(n(r.revenue)), fmtEUR(n(r.cpl), true), fmtEUR(n(r.cpa)), fmtKpi(r.roas, "ratio")])} />;
  }
  if (kind === "goals") {
    if (!rows.length) return <p className="text-sm text-muted">Sem objetivos definidos para este período.</p>;
    return (
      <ul className="space-y-3">
        {rows.map((g) => {
          const money = g.metric === "revenue";
          const f = (v: unknown) => (money ? fmtEUR(n(v)) : fmtNum(Math.round(n(v) ?? 0)));
          return (
            <li key={String(g.id)}>
              <div className="mb-1 flex justify-between gap-2 text-sm">
                <span>{String(g.metric_label)}{g.owner_name ? ` · ${g.owner_name}` : " · Empresa"} <span className="text-xs text-muted">({fmtDate(g.period_start as string)} – {fmtDate(g.period_end as string)})</span></span>
                <span className="text-xs text-muted">{f(g.actual)} / {f(g.target)} · {fmtPct(n(g.progress_pct))}</span>
              </div>
              <ProgressBar pct={n(g.progress_pct)} />
            </li>
          );
        })}
      </ul>
    );
  }
  return null;
}

export function ReportView({ report, catalog, logo }: { report: ReportResult; catalog: ReportCatalog; logo?: string | null }) {
  const chartLabel = Object.fromEntries(catalog.charts.map((c) => [c.key, c.label]));
  const tableLabel = Object.fromEntries(catalog.tables.map((c) => [c.key, c.label]));
  return (
    <div className="space-y-6">
      {report.tenants.map((t) => {
        const summary = { period: report.period, kpis: t.kpis, compare: t.compare } as unknown as Summary;
        const ctx = { summary, charts: t.charts as unknown as Charts, drill: () => undefined };
        return (
          <Card key={t.tenant_id} className="space-y-4 p-5">
            <div className="flex items-start justify-between gap-4 border-b-2 border-brand pb-3">
              <div>
                <h2 className="text-xl font-semibold">{report.name}</h2>
                <p className="text-sm"><strong>{t.tenant_name}</strong> · {fmtDate(report.period.from)} a {fmtDate(report.period.to)}{report.compare ? ` · comparação com ${fmtDate(report.compare.from)} a ${fmtDate(report.compare.to)}` : ""}</p>
                <p className="text-xs text-muted">Gerado em {fmtDateTime(report.generated_at)}</p>
              </div>
              {logo && <img src={logo} alt="Logótipo" className="max-h-14 max-w-40 object-contain" />}
            </div>
            {t.is_demo && <div className="rounded-lg bg-brand px-3 py-1.5 text-xs font-semibold text-white">DADOS DE DEMONSTRAÇÃO — valores fictícios, não representam resultados reais.</div>}
            {report.config.blocks.map((b, i) => (
              <section key={i} className="space-y-2">
                {b.type !== "chart" && (
                  <h3 className="text-sm font-semibold">{b.title || (b.type === "kpis" ? "Indicadores" : b.type === "table" ? tableLabel[b.table] : "Comentário")}</h3>
                )}
                {b.type === "kpis" && <KpiGrid t={t} keys={b.keys} catalog={catalog} />}
                {b.type === "chart" && (
                  <div>
                    {b.title && <h3 className="mb-2 text-sm font-semibold">{b.title}</h3>}
                    {WIDGETS[REPORT_CHART_WIDGET[b.chart]]?.render(ctx) ?? <Empty title={chartLabel[b.chart] ?? b.chart} />}
                  </div>
                )}
                {b.type === "table" && <ReportTable kind={b.table} rows={t.tables[b.table] ?? []} />}
                {b.type === "text" && <p className="whitespace-pre-wrap text-sm">{b.text}</p>}
              </section>
            ))}
            <p className="text-xs text-muted">Conversões e ROAS "declarados pelas plataformas" vêm das plataformas de anúncios; leads, negócios e receita vêm dos registos do CRM. Divisões por zero aparecem como "—".</p>
          </Card>
        );
      })}
    </div>
  );
}
