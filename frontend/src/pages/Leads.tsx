import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { Bot, Plus, UserRound } from "lucide-react";
import { Badge, Button, Card, Empty, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { Pagination } from "@/components/Pagination";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { NewLeadDialog } from "@/components/leads/NewLeadDialog";
import { api } from "@/lib/api";
import { CHANNEL_LABELS, LEAD_STATUS, SOURCE_LABELS, fmtDateTime, label } from "@/lib/format";
import { useLeadFacets } from "@/lib/hooks";
import type { Lead, Paged } from "@/lib/types";
import { useSession } from "@/state/session";

/** Converte uma data DD local (AAAA-MM-DD) num instante ISO no início do dia em Lisboa (aproximação segura). */
const startOf = (d: string) => `${d}T00:00:00`;
const nextDay = (d: string) => {
  const x = new Date(`${d}T00:00:00Z`);
  x.setUTCDate(x.getUTCDate() + 1);
  return x.toISOString().slice(0, 10);
};

export default function LeadsPage({ agent, title = "Leads", subtitle }: { agent?: string; title?: string; subtitle?: string }) {
  const { tenantId, canWrite } = useSession();
  const [params, setParams] = useSearchParams();
  const { data: facets } = useLeadFacets();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [debounced, setDebounced] = useState(search);
  const [drawer, setDrawer] = useState<string | null>(null);
  const [newLead, setNewLead] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(search), 300);
    return () => clearTimeout(t);
  }, [search]);

  const get = (k: string) => params.get(k) ?? "";
  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    next.delete("page");
    setParams(next);
  };
  const page = Number(params.get("page") ?? 1);
  const query = {
    search: debounced,
    status: get("status"),
    to_contact: get("to_contact") === "1" ? true : undefined,
    source: get("source"),
    channel: get("channel"),
    campaign: get("campaign"),
    date_from: get("de") ? startOf(get("de")) : undefined,
    date_to: get("ate") ? startOf(nextDay(get("ate"))) : undefined,
    agent,
    page,
    page_size: 25,
  };
  const { data, isLoading } = useQuery({
    queryKey: ["leads", tenantId, query, agent],
    queryFn: () => api<Paged<Lead>>("/leads", { query }),
    placeholderData: keepPreviousData,
  });
  const items = data?.items;
  const hasFilters = ["status", "to_contact", "source", "channel", "campaign", "de", "ate"].some((k) => params.get(k));

  return (
    <div>
      <PageHeader
        title={title}
        subtitle={subtitle ?? "Cada entrada recebida (formulário, WhatsApp, Rafael, importação) com a respetiva origem e atribuição."}
        actions={canWrite && tenantId && <Button onClick={() => setNewLead(true)}><Plus className="h-4 w-4" /> Nova lead</Button>}
      />
      <div className="mb-3 flex flex-wrap gap-2">
        <Input placeholder="Pesquisar nome, email, telefone, empresa…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-9 w-72" />
        <Select className="h-9 w-auto max-w-60" value={get("status")} onChange={(e) => setParam("status", e.target.value)} aria-label="Estado">
          <option value="">Todos os estados</option>
          {Object.entries(LEAD_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
        <Select className="h-9 w-auto max-w-60" value={get("source")} onChange={(e) => setParam("source", e.target.value)} aria-label="Origem">
          <option value="">Todas as origens</option>
          {facets?.sources.map((s) => <option key={s} value={s}>{label(SOURCE_LABELS, s)}</option>)}
        </Select>
        <Select className="h-9 w-auto max-w-60" value={get("channel")} onChange={(e) => setParam("channel", e.target.value)} aria-label="Canal">
          <option value="">Todos os canais</option>
          {facets?.channels.map((s) => <option key={s} value={s}>{label(CHANNEL_LABELS, s)}</option>)}
        </Select>
        <Select className="h-9 w-auto max-w-60" value={get("campaign")} onChange={(e) => setParam("campaign", e.target.value)} aria-label="Campanha">
          <option value="">Todas as campanhas</option>
          {facets?.campaigns.map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
        <Input type="date" className="h-9 w-40" value={get("de")} onChange={(e) => setParam("de", e.target.value)} aria-label="Data inicial" />
        <Input type="date" className="h-9 w-40" value={get("ate")} onChange={(e) => setParam("ate", e.target.value)} aria-label="Data final" />
        {hasFilters && <Button variant="ghost" size="sm" className="h-9" onClick={() => setParams({})}>Limpar filtros</Button>}
      </div>
      {get("to_contact") === "1" && <p className="mb-2 text-sm"><Badge className="bg-brand/15">Filtro: leads por contactar</Badge></p>}
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="p-8"><Spinner /></div>
        ) : !items?.length ? (
          <Empty title="Sem leads" icon={<UserRound className="h-8 w-8" />}>Ainda não há leads com estes filtros. As leads entram pelos webhooks ou podem ser criadas manualmente.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr>
                  <th className="px-3 py-2">Nome</th>
                  <th className="px-3 py-2">Contacto</th>
                  <th className="px-3 py-2">Estado</th>
                  <th className="px-3 py-2">Origem</th>
                  <th className="px-3 py-2">Canal</th>
                  <th className="px-3 py-2">Campanha</th>
                  <th className="px-3 py-2">Score</th>
                  <th className="px-3 py-2">Responsável</th>
                  <th className="px-3 py-2">Entrada</th>
                </tr>
              </thead>
              <tbody>
                {items.map((l) => (
                  <tr key={l.id} onClick={() => setDrawer(l.contact_id)} className="cursor-pointer border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                    <td className="px-3 py-2">
                      <div className="font-medium">{l.contact_name}</div>
                      {l.company_name && <div className="text-xs text-muted">{l.company_name}</div>}
                    </td>
                    <td className="px-3 py-2 text-xs">
                      <div>{l.email ?? "—"}</div>
                      <div className="text-muted">{l.phone}</div>
                    </td>
                    <td className="px-3 py-2"><Badge className={LEAD_STATUS[l.status]?.cls}>{LEAD_STATUS[l.status]?.label ?? l.status}</Badge></td>
                    <td className="px-3 py-2">{label(SOURCE_LABELS, l.source)}</td>
                    <td className="px-3 py-2">
                      {label(CHANNEL_LABELS, l.channel)}
                      {l.agent && <Badge className="ml-1"><Bot className="h-3 w-3" />{l.agent}</Badge>}
                    </td>
                    <td className="px-3 py-2 text-xs">{l.campaign ?? "—"}</td>
                    <td className="px-3 py-2">{l.lead_score ?? "—"}</td>
                    <td className="px-3 py-2 text-xs">{l.owner_name ?? "—"}</td>
                    <td className="px-3 py-2 text-xs">{fmtDateTime(l.received_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination page={page} pageSize={25} total={data.total} onPage={(p) => { const n = new URLSearchParams(params); n.set("page", String(p)); setParams(n); }} />}
      </Card>
      <ContactDrawer contactId={drawer} onClose={() => setDrawer(null)} />
      <NewLeadDialog open={newLead} onOpenChange={setNewLead} />
    </div>
  );
}
