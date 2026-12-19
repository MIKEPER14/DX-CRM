import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, FileDown, Plus, RotateCcw, Send, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Dialog, Field, Input, Select, Textarea } from "@/components/ui";
import { api, ApiError, apiDownload } from "@/lib/api";
import { fmtDate, fmtDateTime, fmtEUR } from "@/lib/format";
import type { Opportunity, Paged, Proposal, ProposalItem } from "@/lib/types";
import { useSession } from "@/state/session";

export const PROPOSAL_STATUS: Record<string, { label: string; cls: string }> = {
  rascunho: { label: "Rascunho", cls: "bg-neutral-200 text-neutral-700 dark:bg-white/10 dark:text-neutral-200" },
  enviada: { label: "Enviada", cls: "bg-blue-100 text-blue-700" },
  aceite: { label: "Aceite", cls: "bg-green-100 text-green-700" },
  recusada: { label: "Recusada", cls: "bg-red-100 text-red-700" },
  expirada: { label: "Expirada", cls: "bg-amber-100 text-amber-800" },
};
const VAT = [23, 13, 6, 0];
const blankItem = (): ProposalItem => ({ description: "", quantity: 1, unit_price: 0, discount_pct: 0, vat_rate: 23 });
const r2 = (v: number) => Math.round(v * 100) / 100;

/** Totais calculados no browser apenas para pré-visualização; o servidor recalcula ao guardar. */
export function computeTotals(items: ProposalItem[]) {
  let subtotal = 0, discount = 0, vat = 0;
  for (const it of items) {
    const gross = r2((Number(it.quantity) || 0) * (Number(it.unit_price) || 0));
    const disc = r2(gross * (Number(it.discount_pct) || 0) / 100);
    subtotal += gross;
    discount += disc;
    vat += r2((gross - disc) * (Number(it.vat_rate) || 0) / 100);
  }
  return { subtotal: r2(subtotal), discount: r2(discount), vat: r2(vat), total: r2(subtotal - discount + vat) };
}

const addDays = (iso: string, n: number) => {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
};
const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Lisbon" });

export function ProposalDialog({ open, onOpenChange, proposal, defaultOpportunity, opportunities }: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  proposal: Proposal | null;
  defaultOpportunity?: string | null;
  /** Lista fixa (ficha do contacto); sem ela pesquisa-se nas oportunidades. */
  opportunities?: { id: string; title: string }[];
}) {
  const { canWrite } = useSession();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const { data: found } = useQuery({
    queryKey: ["opp-search", search],
    queryFn: () => api<Paged<Opportunity & { stage_name: string }>>("/opportunities", { query: { search, page_size: 20 } }),
    enabled: open && !proposal && !opportunities,
  });
  const [f, setF] = useState({ opportunity_id: "", title: "", issue_date: today(), valid_until: addDays(today(), 30), notes: "", terms: "" });
  const [items, setItems] = useState<ProposalItem[]>([blankItem()]);
  const [decision, setDecision] = useState("");
  useEffect(() => {
    if (!open) return;
    setDecision("");
    if (proposal) {
      setF({ opportunity_id: proposal.opportunity_id, title: proposal.title, issue_date: proposal.issue_date, valid_until: proposal.valid_until ?? "", notes: proposal.notes ?? "", terms: proposal.terms ?? "" });
      setItems(proposal.items.map((i) => ({ description: i.description, quantity: i.quantity, unit_price: i.unit_price, discount_pct: i.discount_pct, vat_rate: i.vat_rate })));
    } else {
      const t = today();
      setF({ opportunity_id: defaultOpportunity ?? opportunities?.[0]?.id ?? "", title: "", issue_date: t, valid_until: addDays(t, 30), notes: "", terms: "Pagamento a 30 dias após aceitação." });
      setItems([blankItem()]);
      setSearch("");
    }
  }, [open, proposal, defaultOpportunity, opportunities]);
  const editable = canWrite && (!proposal || proposal.status === "rascunho");
  const totals = useMemo(() => computeTotals(items), [items]);
  const valid = f.title.trim() && f.opportunity_id && items.length > 0 && items.every((i) => i.description.trim() && Number(i.quantity) > 0 && Number(i.unit_price) >= 0);

  const done = (p: Proposal, msg: string) => {
    toast.success(msg);
    qc.invalidateQueries({ queryKey: ["proposals"] });
    qc.invalidateQueries({ queryKey: ["contact"] });
    return p;
  };
  const body = () => ({
    ...f,
    valid_until: f.valid_until || null,
    notes: f.notes || null,
    terms: f.terms || null,
    items: items.map((i) => ({ ...i, quantity: Number(i.quantity), unit_price: Number(i.unit_price), discount_pct: Number(i.discount_pct) || 0, vat_rate: Number(i.vat_rate) })),
  });
  const save = useMutation({
    mutationFn: () => (proposal ? api<Proposal>(`/proposals/${proposal.id}`, { method: "PATCH", body: body() }) : api<Proposal>("/proposals", { method: "POST", body: body() })),
    onSuccess: (p) => { done(p, proposal ? "Proposta guardada." : `Proposta ${p.number} criada.`); onOpenChange(false); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const status = useMutation({
    mutationFn: (s: { status: string; note?: string }) => api<Proposal>(`/proposals/${proposal!.id}/status`, { method: "POST", body: s }),
    onSuccess: (p) => { done(p, `Proposta marcada como ${PROPOSAL_STATUS[p.status].label.toLowerCase()}.`); onOpenChange(false); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const dup = useMutation({
    mutationFn: () => api<Proposal>(`/proposals/${proposal!.id}/duplicate`, { method: "POST" }),
    onSuccess: (p) => { done(p, `Cópia ${p.number} criada (rascunho).`); onOpenChange(false); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const del = useMutation({
    mutationFn: () => api(`/proposals/${proposal!.id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Proposta eliminada."); qc.invalidateQueries({ queryKey: ["proposals"] }); onOpenChange(false); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const setItem = (i: number, patch: Partial<ProposalItem>) => setItems(items.map((it, j) => (j === i ? { ...it, ...patch } : it)));
  const st = proposal ? PROPOSAL_STATUS[proposal.effective_status] : null;

  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide
      title={proposal ? `Proposta ${proposal.number}` : "Nova proposta"}
      description={proposal ? undefined : "A proposta fica associada à oportunidade. O DX-CRM não a envia por email: descarregue o PDF e marque-a como enviada."}
      footer={
        <>
          {proposal && <Button variant="ghost" onClick={() => apiDownload(`/proposals/${proposal.id}/pdf`).catch((e: ApiError) => toast.error(e.message))}><FileDown className="h-4 w-4" /> PDF</Button>}
          {proposal && canWrite && <Button variant="ghost" loading={dup.isPending} onClick={() => dup.mutate()}><Copy className="h-4 w-4" /> Duplicar</Button>}
          {proposal?.status === "rascunho" && canWrite && <Button variant="ghost" className="text-red-600" loading={del.isPending} onClick={() => window.confirm(`Eliminar o rascunho ${proposal.number}?`) && del.mutate()}><Trash2 className="h-4 w-4" /> Eliminar</Button>}
          {proposal && canWrite && proposal.status === "enviada" && (
            <>
              <Button variant="outline" onClick={() => status.mutate({ status: "rascunho" })}><RotateCcw className="h-4 w-4" /> Voltar a rascunho</Button>
              <Button variant="outline" className="text-red-600" onClick={() => status.mutate({ status: "recusada", note: decision.trim() || undefined })}><X className="h-4 w-4" /> Recusada</Button>
              <Button onClick={() => status.mutate({ status: "aceite", note: decision.trim() || undefined })}><Check className="h-4 w-4" /> Aceite</Button>
            </>
          )}
          {proposal && canWrite && (proposal.status === "aceite" || proposal.status === "recusada") && (
            <Button variant="outline" onClick={() => status.mutate({ status: "enviada" })}><RotateCcw className="h-4 w-4" /> Reabrir (enviada)</Button>
          )}
          {editable && <Button variant={proposal ? "outline" : "primary"} loading={save.isPending} disabled={!valid} onClick={() => save.mutate()}>{proposal ? "Guardar alterações" : "Criar proposta"}</Button>}
          {proposal?.status === "rascunho" && canWrite && <Button loading={status.isPending} onClick={() => status.mutate({ status: "enviada" })}><Send className="h-4 w-4" /> Marcar como enviada</Button>}
        </>
      }
    >
      {proposal && st && (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted">
          <Badge className={st.cls}>{st.label}</Badge>
          {proposal.sent_at && <span>Enviada a {fmtDateTime(proposal.sent_at)}</span>}
          {proposal.decided_at && <span>· Decisão a {fmtDateTime(proposal.decided_at)}{proposal.decision_note ? ` (${proposal.decision_note})` : ""}</span>}
          {proposal.status !== "rascunho" && <span>· Para alterar, volte a rascunho ou duplique.</span>}
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Título" className="sm:col-span-2"><Input value={f.title} disabled={!editable} maxLength={200} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Ex.: Gestão de campanhas Google Ads" autoFocus={!proposal} /></Field>
        <Field label="Oportunidade" className="sm:col-span-2">
          {proposal ? (
            <Input value={proposal.opportunity_title ?? ""} disabled />
          ) : opportunities ? (
            <Select value={f.opportunity_id} onChange={(e) => setF({ ...f, opportunity_id: e.target.value })}>
              {opportunities.map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
            </Select>
          ) : (
            <div className="grid gap-2 sm:grid-cols-[1fr_1.4fr]">
              <Input placeholder="Pesquisar oportunidade…" value={search} onChange={(e) => setSearch(e.target.value)} />
              <Select value={f.opportunity_id} onChange={(e) => setF({ ...f, opportunity_id: e.target.value })}>
                <option value="">Escolha…</option>
                {found?.items.map((o) => <option key={o.id} value={o.id}>{o.title}{o.contact_name ? ` — ${o.contact_name}` : ""}</option>)}
              </Select>
            </div>
          )}
        </Field>
        <Field label="Data"><Input type="date" value={f.issue_date} disabled={!editable} onChange={(e) => setF({ ...f, issue_date: e.target.value })} /></Field>
        <Field label="Válida até"><Input type="date" value={f.valid_until} min={f.issue_date} disabled={!editable} onChange={(e) => setF({ ...f, valid_until: e.target.value })} /></Field>
      </div>

      <div className="mt-4 overflow-x-auto rounded-xl border">
        <table className="w-full min-w-[640px] text-sm">
          <thead className="surface-2 text-left text-xs text-muted">
            <tr>
              <th className="px-2 py-2">Descrição</th>
              <th className="w-20 px-2 py-2 text-right">Qtd.</th>
              <th className="w-28 px-2 py-2 text-right">Preço unit. (€)</th>
              <th className="w-20 px-2 py-2 text-right">Desc. %</th>
              <th className="w-28 px-2 py-2 text-right">IVA</th>
              <th className="w-28 px-2 py-2 text-right">Total s/ IVA</th>
              {editable && <th className="w-8" />}
            </tr>
          </thead>
          <tbody>
            {items.map((it, i) => {
              const net = r2((Number(it.quantity) || 0) * (Number(it.unit_price) || 0) * (1 - (Number(it.discount_pct) || 0) / 100));
              return (
                <tr key={i} className="border-t">
                  <td className="px-2 py-1.5"><Input className="h-9" aria-label={`Descrição da linha ${i + 1}`} value={it.description} disabled={!editable} onChange={(e) => setItem(i, { description: e.target.value })} /></td>
                  <td className="px-2 py-1.5"><Input className="h-9 text-right" type="number" min={0} step="any" aria-label="Quantidade" value={it.quantity} disabled={!editable} onChange={(e) => setItem(i, { quantity: e.target.value as unknown as number })} /></td>
                  <td className="px-2 py-1.5"><Input className="h-9 text-right" type="number" min={0} step="0.01" aria-label="Preço unitário" value={it.unit_price} disabled={!editable} onChange={(e) => setItem(i, { unit_price: e.target.value as unknown as number })} /></td>
                  <td className="px-2 py-1.5"><Input className="h-9 text-right" type="number" min={0} max={100} step="any" aria-label="Desconto" value={it.discount_pct} disabled={!editable} onChange={(e) => setItem(i, { discount_pct: e.target.value as unknown as number })} /></td>
                  <td className="px-2 py-1.5">
                    <Select className="h-9 px-2 pr-7" aria-label="Taxa de IVA" value={String(it.vat_rate)} disabled={!editable} onChange={(e) => setItem(i, { vat_rate: Number(e.target.value) })}>
                      {VAT.map((v) => <option key={v} value={v}>{v}%</option>)}
                    </Select>
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{fmtEUR(net, true)}</td>
                  {editable && (
                    <td className="px-1"><Button size="icon" variant="ghost" className="h-8 w-8" disabled={items.length === 1} onClick={() => setItems(items.filter((_, j) => j !== i))} aria-label={`Remover linha ${i + 1}`}><X className="h-4 w-4" /></Button></td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
        {editable && <div className="border-t p-2"><Button size="sm" variant="ghost" onClick={() => setItems([...items, blankItem()])}><Plus className="h-4 w-4" /> Adicionar linha</Button></div>}
      </div>
      <dl className="ml-auto mt-3 grid w-full max-w-xs grid-cols-2 gap-y-1 text-sm">
        <dt className="text-muted">Subtotal</dt><dd className="text-right tabular-nums">{fmtEUR(totals.subtotal, true)}</dd>
        {totals.discount > 0 && <><dt className="text-muted">Descontos</dt><dd className="text-right tabular-nums">−{fmtEUR(totals.discount, true)}</dd></>}
        <dt className="text-muted">IVA</dt><dd className="text-right tabular-nums">{fmtEUR(totals.vat, true)}</dd>
        <dt className="border-t pt-1 font-semibold">Total</dt><dd className="border-t pt-1 text-right font-semibold tabular-nums text-brand">{fmtEUR(totals.total, true)}</dd>
      </dl>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label="Observações"><Textarea rows={3} value={f.notes} disabled={!editable} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        <Field label="Condições"><Textarea rows={3} value={f.terms} disabled={!editable} onChange={(e) => setF({ ...f, terms: e.target.value })} /></Field>
      </div>
      {proposal?.status === "enviada" && canWrite && (
        <Field label="Nota da decisão (opcional)" className="mt-3"><Input value={decision} maxLength={500} placeholder="Ex.: assinada pelo cliente; preço acima do orçamento…" onChange={(e) => setDecision(e.target.value)} /></Field>
      )}
      {proposal && <p className="mt-2 text-xs text-muted">Criada por {proposal.created_by_name ?? "—"} a {fmtDate(proposal.created_at)}.</p>}
    </Dialog>
  );
}

export function ProposalTable({ items, onOpen, showContact = true }: { items: Proposal[]; onOpen: (p: Proposal) => void; showContact?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-xl border">
      <table className="w-full text-sm">
        <thead className="surface-2 text-left text-xs text-muted">
          <tr>
            <th className="px-3 py-2">Número</th>
            <th className="px-3 py-2">Título</th>
            {showContact && <th className="px-3 py-2">Contacto</th>}
            <th className="px-3 py-2">Data</th>
            <th className="px-3 py-2">Validade</th>
            <th className="px-3 py-2">Estado</th>
            <th className="px-3 py-2 text-right">Total</th>
          </tr>
        </thead>
        <tbody>
          {items.map((p) => (
            <tr key={p.id} className="cursor-pointer border-t hover:bg-black/[.03] dark:hover:bg-white/5" onClick={() => onOpen(p)}>
              <td className="px-3 py-2 font-medium">
                <button className="hover:text-brand" onClick={(e) => { e.stopPropagation(); onOpen(p); }}>{p.number}</button>
                {p.is_demo && <Badge className="ml-1.5">Demo</Badge>}
              </td>
              <td className="px-3 py-2">{p.title}</td>
              {showContact && <td className="px-3 py-2">{p.contact_name ?? "—"}</td>}
              <td className="px-3 py-2">{fmtDate(p.issue_date)}</td>
              <td className="px-3 py-2">{fmtDate(p.valid_until)}</td>
              <td className="px-3 py-2"><Badge className={PROPOSAL_STATUS[p.effective_status].cls}>{PROPOSAL_STATUS[p.effective_status].label}</Badge></td>
              <td className="px-3 py-2 text-right font-medium tabular-nums">{fmtEUR(p.total, true)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
