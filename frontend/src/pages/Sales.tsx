import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ShoppingCart } from "lucide-react";
import { Pagination } from "@/components/Pagination";
import { WIDGETS, type Charts, type Summary } from "@/components/dashboard/widgets";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { Card, Empty, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { addDaysISO, fromLisbonInput } from "@/lib/datetime";
import { SOURCE_LABELS, fmtDate, fmtEUR, fmtNum, label } from "@/lib/format";
import { PERIOD_LABELS, periodRange, type PeriodKey } from "@/lib/periods";
import type { Opportunity, Paged } from "@/lib/types";
import { useSession } from "@/state/session";

export default function SalesPage() {
  const { tenantId } = useSession();
  const [period, setPeriod] = useState<PeriodKey>("year");
  const [custom, setCustom] = useState(periodRange("30d"));
  const [page, setPage] = useState(1);
  const [contact, setContact] = useState<string | null>(null);
  const range = period === "custom" ? custom : periodRange(period);
  const { data: summary } = useQuery({
    queryKey: ["summary", tenantId, "sales", range],
    queryFn: () => api<Summary>("/dashboard/summary", { query: { date_from: range.from, date_to: range.to, compare: "previous" } }),
    placeholderData: (p) => p,
  });
  const { data: charts } = useQuery({
    queryKey: ["charts", tenantId, "sales", range],
    queryFn: () => api<Charts>("/dashboard/charts", { query: { date_from: range.from, date_to: range.to } }),
    placeholderData: (p) => p,
  });
  const { data: list, isLoading } = useQuery({
    queryKey: ["opportunities", tenantId, "won", range, page],
    queryFn: () =>
      api<Paged<Opportunity>>("/opportunities", {
        query: { status: "won", closed_from: fromLisbonInput(`${range.from}T00:00`), closed_to: fromLisbonInput(`${addDaysISO(range.to, 1)}T00:00`), page, page_size: 50 },
      }),
    placeholderData: (p) => p,
  });
  const k = summary?.kpis;
  const ctx = { summary, charts, drill: () => undefined };
  return (
    <div>
      <PageHeader title="Vendas" subtitle="Negócios ganhos registados no CRM (data de fecho no período)." />
      <div className="mb-3 flex flex-wrap gap-2">
        <Select className="h-9 w-auto" value={period} onChange={(e) => { setPeriod(e.target.value as PeriodKey); setPage(1); }} aria-label="Período">
          {Object.entries(PERIOD_LABELS).map(([key, v]) => <option key={key} value={key}>{v}</option>)}
        </Select>
        {period === "custom" && (
          <>
            <Input type="date" className="h-9 w-auto" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} aria-label="De" />
            <Input type="date" className="h-9 w-auto" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} aria-label="Até" />
          </>
        )}
      </div>
      <div className="mb-3 grid grid-cols-2 gap-2 lg:grid-cols-4">
        {[["Negócios ganhos", fmtNum(k?.won_deals)], ["Receita comercial", fmtEUR(k?.revenue)], ["Valor médio por negócio", fmtEUR(k?.avg_deal_value)], ["Taxa de conversão", k?.conversion_rate == null ? "—" : `${k.conversion_rate.toLocaleString("pt-PT", { maximumFractionDigits: 1 })}%`]].map(([l, v]) => (
          <Card key={l} className="p-3"><div className="text-xs text-muted">{l}</div><div className="text-xl font-semibold">{v}</div></Card>
        ))}
      </div>
      <div className="mb-3">{WIDGETS.sales_monthly.render(ctx)}</div>
      <Card className="p-0">
        {isLoading ? <Spinner /> : !list?.items.length ? (
          <Empty title="Sem vendas no período" icon={<ShoppingCart className="h-8 w-8" />} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr><th className="px-3 py-2">Negócio</th><th className="px-3 py-2">Contacto</th><th className="px-3 py-2">Fechado em</th><th className="px-3 py-2">Origem / campanha</th><th className="px-3 py-2">Responsável</th><th className="px-3 py-2 text-right">Valor</th></tr>
              </thead>
              <tbody>
                {list.items.map((o) => (
                  <tr key={o.id} className="border-t">
                    <td className="px-3 py-2">{o.title}</td>
                    <td className="px-3 py-2"><button className="text-brand hover:underline" onClick={() => setContact(o.contact_id)}>{o.contact_name ?? "—"}</button></td>
                    <td className="px-3 py-2">{fmtDate(o.closed_at)}</td>
                    <td className="px-3 py-2">{label(SOURCE_LABELS, o.source)}{o.campaign ? ` · ${o.campaign}` : ""}</td>
                    <td className="px-3 py-2">{o.owner_name ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-medium">{fmtEUR(o.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list && list.total > list.page_size && <Pagination page={page} pageSize={list.page_size} total={list.total} onPage={setPage} />}
      </Card>
      <ContactDrawer contactId={contact} onClose={() => setContact(null)} />
    </div>
  );
}
