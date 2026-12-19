import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { fmtKpi } from "@/components/bi/ReportView";
import { Card, Field, Input, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { addDaysISO } from "@/lib/datetime";
import { fmtDate, fmtPct, todayLisbon } from "@/lib/format";
import type { ReportCatalog } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

const LOWER_IS_BETTER = new Set(["avg_response_hours", "lost_deals", "lost_leads", "to_contact_leads", "tasks_overdue", "marketing.cpl", "marketing.cpa", "marketing.cpc", "marketing.cpm", "marketing.cac"]);
type K = Record<string, unknown> & { marketing?: Record<string, unknown> | null };
const kv = (o: K | undefined, k: string) => (k.startsWith("marketing.") ? o?.marketing?.[k.slice(10)] : o?.[k]);

export default function ComparePage() {
  const { tenantId } = useSession();
  const today = todayLisbon();
  const [a, setA] = useState({ from: addDaysISO(today, -29), to: today });
  const [b, setB] = useState({ from: addDaysISO(today, -394), to: addDaysISO(today, -365) });
  const { data: catalog } = useQuery({ queryKey: ["report-catalog"], queryFn: () => api<ReportCatalog>("/reports/catalog"), staleTime: Infinity });
  const valid = a.from <= a.to && b.from <= b.to;
  const { data, isFetching, error } = useQuery({
    queryKey: ["compare", tenantId, a, b],
    queryFn: () => api<{ kpis: K; compare: { kpis: K; delta_pct: K } }>("/dashboard/summary", { query: { date_from: a.from, date_to: a.to, compare: "custom", compare_from: b.from, compare_to: b.to } }),
    enabled: valid,
    placeholderData: (p) => p,
  });
  const groups = catalog ? [...new Set(catalog.kpis.map((k) => k.group))] : [];
  return (
    <div>
      <PageHeader title="Comparação de períodos" subtitle="Compare quaisquer dois períodos. Os indicadores atuais (pipeline, previsão, tarefas em atraso) não dependem do período e aparecem iguais nos dois lados." />
      <Card className="mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Período A — de"><Input type="date" value={a.from} onChange={(e) => setA({ ...a, from: e.target.value })} /></Field>
        <Field label="Período A — até"><Input type="date" value={a.to} onChange={(e) => setA({ ...a, to: e.target.value })} /></Field>
        <Field label="Período B — de"><Input type="date" value={b.from} onChange={(e) => setB({ ...b, from: e.target.value })} /></Field>
        <Field label="Período B — até"><Input type="date" value={b.to} onChange={(e) => setB({ ...b, to: e.target.value })} /></Field>
        {!valid && <p className="text-sm text-red-600 sm:col-span-2 lg:col-span-4">A data final de cada período tem de ser igual ou posterior à inicial.</p>}
        {error && <p className="text-sm text-red-600 sm:col-span-2 lg:col-span-4">{(error as Error).message}</p>}
      </Card>
      {!data || !catalog ? <Spinner /> : (
        <Card className={cn("overflow-x-auto p-0", isFetching && "opacity-60")}>
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr>
                <th className="px-3 py-2">Indicador</th>
                <th className="px-3 py-2 text-right">A: {fmtDate(a.from)} – {fmtDate(a.to)}</th>
                <th className="px-3 py-2 text-right">B: {fmtDate(b.from)} – {fmtDate(b.to)}</th>
                <th className="px-3 py-2 text-right">Variação A vs B</th>
              </tr>
            </thead>
            {groups.map((g) => (
              <tbody key={g}>
                <tr><td colSpan={4} className="bg-black/[0.03] px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-muted dark:bg-white/[0.04]">{g}</td></tr>
                {catalog.kpis.filter((k) => k.group === g).map((k) => {
                  const d = kv(data.compare.delta_pct, k.key) as number | null | undefined;
                  const good = d === null || d === undefined ? null : LOWER_IS_BETTER.has(k.key) ? d <= 0 : d >= 0;
                  return (
                    <tr key={k.key} className="border-t">
                      <td className="px-3 py-1.5">{k.label}</td>
                      <td className="px-3 py-1.5 text-right font-medium tabular-nums">{fmtKpi(kv(data.kpis, k.key), k.format)}</td>
                      <td className="px-3 py-1.5 text-right tabular-nums">{fmtKpi(kv(data.compare.kpis, k.key), k.format)}</td>
                      <td className="px-3 py-1.5 text-right">
                        {d === null || d === undefined || !isFinite(d) ? <span className="text-muted">—</span> : (
                          <span className={cn("inline-flex items-center font-medium", Math.abs(d) < 0.05 ? "text-muted" : good ? "text-green-600" : "text-red-600")}>
                            {d >= 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}{fmtPct(Math.abs(d))}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            ))}
          </table>
        </Card>
      )}
    </div>
  );
}
