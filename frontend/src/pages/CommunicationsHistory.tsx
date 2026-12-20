import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, Paperclip } from "lucide-react";
import { Badge, Card, Empty, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { Pagination } from "@/components/Pagination";
import { ChannelIcon, KIND_META, MSG_STATUS } from "@/components/inbox/shared";
import { api } from "@/lib/api";
import { fmtDateTime, label } from "@/lib/format";
import type { HistoryMessage } from "@/lib/types";
import { useSession } from "@/state/session";

const PAGE = 50;

export default function CommunicationsHistoryPage() {
  const { tenantId } = useSession();
  const [kind, setKind] = useState("");
  const [direction, setDirection] = useState("");
  const [q, setQ] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const { data, isLoading } = useQuery({
    queryKey: ["comm-history", tenantId, kind, direction, q, from, to, page],
    queryFn: () => api<{ total: number; items: HistoryMessage[] }>("/inbox/messages", {
      query: { kind, direction, q, date_from: from, date_to: to, limit: PAGE, offset: (page - 1) * PAGE },
    }),
  });
  const reset = <T,>(fn: (v: T) => void) => (v: T) => { fn(v); setPage(1); };
  return (
    <div className="space-y-4">
      <PageHeader title="Histórico de Comunicações" subtitle="Todas as mensagens recebidas e enviadas em todos os canais, com notas internas." />
      <Card className="flex flex-wrap items-end gap-2 p-3">
        <Select className="h-9 w-44" value={kind} onChange={(e) => reset(setKind)(e.target.value)} aria-label="Canal">
          <option value="">Todos os canais</option>
          {Object.entries(KIND_META).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
        <Select className="h-9 w-40" value={direction} onChange={(e) => reset(setDirection)(e.target.value)} aria-label="Sentido">
          <option value="">Todas</option>
          <option value="in">Recebidas</option>
          <option value="out">Enviadas</option>
          <option value="note">Notas internas</option>
        </Select>
        <Input className="h-9 w-56" placeholder="Pesquisar texto ou nome…" value={q} onChange={(e) => reset(setQ)(e.target.value)} aria-label="Pesquisar" />
        <label className="text-xs text-muted">De <Input type="date" className="h-9" value={from} onChange={(e) => reset(setFrom)(e.target.value)} /></label>
        <label className="text-xs text-muted">Até <Input type="date" className="h-9" value={to} onChange={(e) => reset(setTo)(e.target.value)} /></label>
      </Card>
      <Card className="p-0">
        {isLoading ? <div className="p-4"><Spinner /></div> : !data?.items.length ? <Empty title="Sem mensagens" icon={<Activity className="h-8 w-8" />} /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Canal</th><th className="px-3 py-2">Contacto</th><th className="px-3 py-2">Sentido</th><th className="px-3 py-2">Mensagem</th><th className="px-3 py-2">Estado</th></tr>
              </thead>
              <tbody>
                {data.items.map((m) => (
                  <tr key={m.id} className="border-t align-top">
                    <td className="whitespace-nowrap px-3 py-2">{fmtDateTime(m.created_at)}</td>
                    <td className="px-3 py-2"><span className="flex items-center gap-1.5"><ChannelIcon kind={m.channel.kind} className="h-5 w-5" /> {m.channel.name}</span></td>
                    <td className="px-3 py-2"><Link className="hover:text-brand hover:underline" to={`/caixa-entrada?c=${m.conversation_id}`}>{m.display_name ?? "—"}</Link></td>
                    <td className="whitespace-nowrap px-3 py-2">{m.direction === "in" ? "Recebida" : m.direction === "out" ? (m.sender === "agent" ? "Enviada (agente)" : `Enviada${m.user_name ? ` · ${m.user_name}` : ""}`) : `Nota${m.user_name ? ` · ${m.user_name}` : ""}`}</td>
                    <td className="max-w-md px-3 py-2">
                      <div className="line-clamp-3 whitespace-pre-wrap break-words">{m.template ? `[Modelo ${m.template.name}] ` : ""}{m.body ?? ""}</div>
                      {m.attachments.length > 0 && <div className="mt-0.5 flex items-center gap-1 text-xs text-muted"><Paperclip className="h-3 w-3" />{m.attachments.map((a) => a.filename).join(", ")}</div>}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">{label(MSG_STATUS, m.status)}{m.is_demo && <Badge className="ml-1 bg-brand/15 text-brand-600">DEMO</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > PAGE && <Pagination page={page} pageSize={PAGE} total={data.total} onPage={setPage} />}
      </Card>
    </div>
  );
}
