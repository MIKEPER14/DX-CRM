import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Coins } from "lucide-react";
import { fmtKpi } from "@/components/bi/ReportView";
import { Card, Empty, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { SOURCE_LABELS, fmtEUR, fmtNum, fmtPct, label } from "@/lib/format";
import { PERIOD_LABELS, periodRange, type PeriodKey } from "@/lib/periods";
import type { ProfitRow } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

export default function ProfitabilityPage() {
  const { tenantId } = useSession();
  const [period, setPeriod] = useState<PeriodKey>("30d");
  const [custom, setCustom] = useState(periodRange("30d"));
  const [group, setGroup] = useState<"campaign" | "source">("campaign");
  const range = period === "custom" ? custom : periodRange(period);
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["profitability", tenantId, range, group],
    queryFn: () => api<{ rows: ProfitRow[]; totals: ProfitRow }>("/bi/profitability", { query: { date_from: range.from, date_to: range.to, group } }),
    placeholderData: (p) => p,
  });
  const t = data?.totals;
  return (
    <div>
      <PageHeader title="Rentabilidade" subtitle="Investimento das plataformas cruzado com as leads, negócios e receita registados no CRM. As conversões declaradas pelas plataformas não são somadas aos resultados do CRM." />
      <div className="mb-3 flex flex-wrap gap-2">
        <Select className="h-9 w-auto" value={period} onChange={(e) => setPeriod(e.target.value as PeriodKey)} aria-label="Período">
          {Object.entries(PERIOD_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        {period === "custom" && (
          <>
            <Input type="date" className="h-9 w-auto" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} aria-label="De" />
            <Input type="date" className="h-9 w-auto" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} aria-label="Até" />
          </>
        )}
        <Select className="h-9 w-auto" value={group} onChange={(e) => setGroup(e.target.value as "campaign" | "source")} aria-label="Agrupar por">
          <option value="campaign">Por campanha</option>
          <option value="source">Por origem</option>
        </Select>
      </div>
      {t && (
        <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          {[["Investimento", fmtEUR(t.spend)], ["Leads (CRM)", fmtNum(t.leads)], ["Negócios ganhos", fmtNum(t.won)], ["Receita (CRM)", fmtEUR(t.revenue)], ["CPL", fmtEUR(t.cpl, true)], ["ROAS (CRM)", fmtKpi(t.roas, "ratio")]].map(([l, v]) => (
            <Card key={l} className="p-3"><div className="text-xs text-muted">{l}</div><div className="text-lg font-semibold">{v}</div></Card>
          ))}
        </div>
      )}
      {isLoading ? <Spinner /> : !data?.rows.length ? (
        <Card><Empty title="Sem dados no período" icon={<Coins className="h-8 w-8" />}>Sem investimento importado nem leads atribuídas a campanhas neste período.</Empty></Card>
      ) : (
        <Card className={cn("overflow-x-auto p-0", isFetching && "opacity-60")}>
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr>
                <th className="px-3 py-2">Origem</th>
                {group === "campaign" && <th className="px-3 py-2">Campanha</th>}
                <th className="px-3 py-2 text-right">Investimento</th>
                <th className="px-3 py-2 text-right">Cliques</th>
                <th className="px-3 py-2 text-right" title="Declaradas pelas plataformas">Conv. (plataforma)</th>
                <th className="px-3 py-2 text-right">Leads (CRM)</th>
                <th className="px-3 py-2 text-right">Ganhos</th>
                <th className="px-3 py-2 text-right">Conversão</th>
                <th className="px-3 py-2 text-right">Receita</th>
                <th className="px-3 py-2 text-right">CPL</th>
                <th className="px-3 py-2 text-right">CPA</th>
                <th className="px-3 py-2 text-right">ROAS</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={`${r.source}-${r.campaign}`} className="border-t">
                  <td className="px-3 py-1.5">{label(SOURCE_LABELS, r.source)}</td>
                  {group === "campaign" && <td className="px-3 py-1.5">{r.campaign ?? "—"}</td>}
                  <td className="px-3 py-1.5 text-right tabular-nums">{r.spend ? fmtEUR(r.spend, true) : "—"}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{r.clicks ? fmtNum(r.clicks) : "—"}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums text-muted">{r.platform_conversions ? fmtNum(Math.round(r.platform_conversions)) : "—"}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{fmtNum(r.leads)}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{fmtNum(r.won)}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{fmtPct(r.conversion_rate)}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{fmtEUR(r.revenue)}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{fmtEUR(r.cpl, true)}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{fmtEUR(r.cpa)}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums font-medium">{fmtKpi(r.roas, "ratio")}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="border-t px-3 py-2 text-xs text-muted">CPL = Investimento / Leads atribuídas · CPA = Investimento / Negócios ganhos · ROAS = Receita registada no CRM / Investimento · Conversão = Ganhos / Leads × 100.</p>
        </Card>
      )}
    </div>
  );
}
