import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { Briefcase } from "lucide-react";
import { Badge, Card, Empty, Input, PageHeader, Select, Spinner, Button } from "@/components/ui";
import { Pagination } from "@/components/Pagination";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { ExportMenu } from "@/components/io/ExportMenu";
import { api } from "@/lib/api";
import { SOURCE_LABELS, fmtDate, fmtEUR, label } from "@/lib/format";
import type { Opportunity, Paged } from "@/lib/types";
import { useSession } from "@/state/session";

const STATUS = { open: "Em aberto", won: "Ganho", lost: "Perdido" } as const;
const nextDay = (d: string) => {
  const x = new Date(`${d}T00:00:00Z`);
  x.setUTCDate(x.getUTCDate() + 1);
  return x.toISOString().slice(0, 10);
};

export default function OpportunitiesPage() {
  const { tenantId, canWrite } = useSession();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [drawer, setDrawer] = useState<string | null>(null);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(search), 300);
    return () => clearTimeout(t);
  }, [search]);
  const get = (k: string) => params.get(k) ?? "";
  const set = (k: string, v: string) => {
    const n = new URLSearchParams(params);
    if (v) n.set(k, v);
    else n.delete(k);
    n.delete("page");
    setParams(n);
  };
  const page = Number(get("page") || 1);
  const query = {
    search: debounced,
    status: get("status"),
    closed_from: get("de") ? `${get("de")}T00:00:00` : undefined,
    closed_to: get("ate") ? `${nextDay(get("ate"))}T00:00:00` : undefined,
    page,
    page_size: 50,
  };
  const { data, isLoading } = useQuery({
    queryKey: ["opps", tenantId, query],
    queryFn: () => api<Paged<Opportunity>>("/opportunities", { query }),
    placeholderData: keepPreviousData,
  });
  return (
    <div>
      <PageHeader
        title="Oportunidades"
        subtitle="Todos os negócios de todos os funis. Para mover entre fases use o Funil Comercial."
        actions={canWrite && tenantId ? <ExportMenu path="/export/opportunities" query={{ status: get("status") || undefined }} /> : undefined}
      />
      <div className="mb-3 flex flex-wrap gap-2">
        <Input placeholder="Pesquisar…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-9 w-64" />
        <Select className="h-9 w-auto max-w-60" value={get("status")} onChange={(e) => set("status", e.target.value)} aria-label="Estado">
          <option value="">Todos os estados</option>
          {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        <Input type="date" className="h-9 w-40" value={get("de")} onChange={(e) => set("de", e.target.value)} aria-label="Fechadas desde" title="Fechadas desde" />
        <Input type="date" className="h-9 w-40" value={get("ate")} onChange={(e) => set("ate", e.target.value)} aria-label="Fechadas até" title="Fechadas até" />
        {params.toString() && <Button variant="ghost" size="sm" className="h-9" onClick={() => setParams({})}>Limpar filtros</Button>}
      </div>
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="p-8"><Spinner /></div>
        ) : !data?.items.length ? (
          <Empty title="Sem oportunidades" icon={<Briefcase className="h-8 w-8" />} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr>
                  <th className="px-3 py-2">Oportunidade</th>
                  <th className="px-3 py-2">Fase</th>
                  <th className="px-3 py-2">Estado</th>
                  <th className="px-3 py-2 text-right">Valor</th>
                  <th className="px-3 py-2 text-right">Ponderado</th>
                  <th className="px-3 py-2">Responsável</th>
                  <th className="px-3 py-2">Origem</th>
                  <th className="px-3 py-2">Fecho</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((o) => (
                  <tr key={o.id} onClick={() => setDrawer(o.contact_id)} className="cursor-pointer border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                    <td className="px-3 py-2"><div className="font-medium">{o.contact_name}</div><div className="text-xs text-muted">{o.title}</div></td>
                    <td className="px-3 py-2"><Badge><span className="h-2 w-2 rounded-full" style={{ background: o.stage_color }} />{o.stage_name}</Badge></td>
                    <td className="px-3 py-2">{STATUS[o.status]}{o.lost_reason && <div className="text-xs text-muted">{o.lost_reason}</div>}</td>
                    <td className="px-3 py-2 text-right font-medium">{fmtEUR(o.value)}</td>
                    <td className="px-3 py-2 text-right text-muted">{fmtEUR(o.weighted_value)}</td>
                    <td className="px-3 py-2 text-xs">{o.owner_name ?? "—"}</td>
                    <td className="px-3 py-2 text-xs">{label(SOURCE_LABELS, o.source)}{o.campaign && <div className="text-muted">{o.campaign}</div>}</td>
                    <td className="px-3 py-2 text-xs">{fmtDate(o.closed_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination page={page} pageSize={50} total={data.total} onPage={(p) => { const n = new URLSearchParams(params); n.set("page", String(p)); setParams(n); }} />}
      </Card>
      <ContactDrawer contactId={drawer} onClose={() => setDrawer(null)} />
    </div>
  );
}
