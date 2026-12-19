import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, Plus } from "lucide-react";
import { Pagination } from "@/components/Pagination";
import { PROPOSAL_STATUS, ProposalDialog, ProposalTable } from "@/components/proposals/ProposalDialog";
import { RequireTenant } from "@/components/RequireTenant";
import { Button, Card, Empty, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtEUR, fmtNum } from "@/lib/format";
import type { Proposal, ProposalList } from "@/lib/types";
import { useSession } from "@/state/session";

const PAGE = 50;

function ProposalsInner() {
  const { tenantId, canWrite } = useSession();
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [dlg, setDlg] = useState<{ open: boolean; p: Proposal | null }>({ open: false, p: null });
  const { data, isLoading } = useQuery({
    queryKey: ["proposals", tenantId, status, search, page],
    queryFn: () => api<ProposalList>("/proposals", { query: { status, search, page, page_size: PAGE } }),
    placeholderData: (p) => p,
  });
  const sum = data?.summary ?? {};
  const tile = (key: string, label: string) => (
    <button key={key} onClick={() => { setStatus(status === key ? "" : key); setPage(1); }}
      className={`rounded-xl border p-3 text-left transition ${status === key ? "border-brand ring-1 ring-brand" : "hover:border-brand/50"}`}>
      <div className="text-xs text-muted">{label}</div>
      <div className="text-lg font-semibold">{fmtNum(sum[key]?.count ?? 0)}</div>
      <div className="text-xs text-muted">{fmtEUR(sum[key]?.total ?? 0)}</div>
    </button>
  );
  return (
    <div>
      <PageHeader title="Propostas" subtitle="Propostas comerciais ligadas às oportunidades, com IVA, descontos e PDF."
        actions={canWrite && <Button onClick={() => setDlg({ open: true, p: null })}><Plus className="h-4 w-4" /> Nova proposta</Button>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {tile("rascunho", "Rascunhos")}
        {tile("enviada", "Enviadas (total)")}
        {tile("aceite", "Aceites")}
        {tile("recusada", "Recusadas")}
      </div>
      <Card className="p-0">
        <div className="flex flex-wrap gap-2 border-b p-3">
          <Input className="h-9 max-w-xs" placeholder="Pesquisar por número ou título…" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          <Select className="h-9 w-52" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} aria-label="Estado">
            <option value="">Todos os estados</option>
            {Object.entries(PROPOSAL_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </Select>
        </div>
        {isLoading ? <div className="p-6"><Spinner /></div> : !data?.items.length ? (
          <Empty title="Sem propostas" icon={<FileText className="h-8 w-8" />}>Crie uma proposta a partir daqui ou da ficha do contacto.</Empty>
        ) : (
          <div className="p-3"><ProposalTable items={data.items} onOpen={(p) => setDlg({ open: true, p })} /></div>
        )}
        {data && data.total > 0 && <Pagination page={page} pageSize={PAGE} total={data.total} onPage={setPage} />}
      </Card>
      <ProposalDialog open={dlg.open} proposal={dlg.p} onOpenChange={(o) => setDlg({ open: o, p: o ? dlg.p : null })} />
    </div>
  );
}

export default function ProposalsPage() {
  return <RequireTenant><ProposalsInner /></RequireTenant>;
}
