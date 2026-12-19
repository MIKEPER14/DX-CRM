import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Field, Select } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { SOURCE_LABELS, fmtDate, fmtEUR, fmtRelativeDays, label } from "@/lib/format";
import type { Board, Opportunity } from "@/lib/types";

interface Preview {
  to_stage: string;
  movable: number;
  skipped: number;
  preview: { id: string; title: string; from_stage: string; problem: string | null }[];
}

export function OpportunityTable({ board, onOpen, canWrite }: { board: Board; onOpen: (o: Opportunity) => void; canWrite: boolean }) {
  const qc = useQueryClient();
  const rows = useMemo(() => board.columns.flatMap((c) => c.cards.map((o) => ({ o, stage: c.stage }))), [board]);
  const [sel, setSel] = useState<string[]>([]);
  const [target, setTarget] = useState("");
  const [lostReason, setLostReason] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const stages = board.columns.map((c) => c.stage);
  const targetStage = stages.find((s) => s.id === target);

  const body = (confirm: boolean) => ({
    opportunity_ids: sel,
    stage_id: target,
    confirm,
    updates: targetStage?.kind === "lost" && lostReason ? { lost_reason: lostReason } : {},
  });
  const askPreview = async () => {
    setBusy(true);
    try {
      setPreview(await api<Preview>("/opportunities/bulk-move", { method: "POST", body: body(false) }));
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };
  const confirm = async () => {
    setBusy(true);
    try {
      const r = await api<{ moved: number; skipped: number }>("/opportunities/bulk-move", { method: "POST", body: body(true) });
      toast.success(`${r.moved} oportunidade(s) movida(s)${r.skipped ? `, ${r.skipped} ignorada(s)` : ""}.`);
      setPreview(null);
      setSel([]);
      qc.invalidateQueries({ queryKey: ["board"] });
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="overflow-hidden">
      {canWrite && sel.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-b bg-brand/5 px-3 py-2 text-sm">
          <b>{sel.length} selecionada(s)</b>
          <Select value={target} onChange={(e) => setTarget(e.target.value)} className="h-8 w-52">
            <option value="">Mover para a fase…</option>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
          {targetStage?.kind === "lost" && (
            <Select value={lostReason} onChange={(e) => setLostReason(e.target.value)} className="h-8 w-48">
              <option value="">Motivo de perda…</option>
              {targetStage.loss_reasons.map((r) => <option key={r}>{r}</option>)}
            </Select>
          )}
          <Button size="sm" disabled={!target} loading={busy} onClick={askPreview}>Pré-visualizar</Button>
          <Button size="sm" variant="ghost" onClick={() => setSel([])}>Limpar seleção</Button>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="surface-2 text-left text-xs text-muted">
            <tr>
              {canWrite && (
                <th className="w-8 px-3 py-2">
                  <input type="checkbox" className="accent-[#FF6600]" aria-label="Selecionar todas" checked={sel.length === rows.length && rows.length > 0} onChange={(e) => setSel(e.target.checked ? rows.map((r) => r.o.id) : [])} />
                </th>
              )}
              <th className="px-3 py-2">Lead / Oportunidade</th>
              <th className="px-3 py-2">Fase</th>
              <th className="px-3 py-2 text-right">Valor</th>
              <th className="px-3 py-2">Responsável</th>
              <th className="px-3 py-2">Origem</th>
              <th className="px-3 py-2">Score</th>
              <th className="px-3 py-2">Na fase</th>
              <th className="px-3 py-2">Próxima ação</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ o, stage }) => (
              <tr key={o.id} className="border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                {canWrite && (
                  <td className="px-3 py-2">
                    <input type="checkbox" className="accent-[#FF6600]" aria-label={`Selecionar ${o.title}`} checked={sel.includes(o.id)} onChange={(e) => setSel(e.target.checked ? [...sel, o.id] : sel.filter((x) => x !== o.id))} />
                  </td>
                )}
                <td className="px-3 py-2">
                  <button onClick={() => onOpen(o)} className="text-left hover:text-brand">
                    <div className="font-medium">{o.contact_name}</div>
                    <div className="text-xs text-muted">{o.title}</div>
                  </button>
                </td>
                <td className="px-3 py-2"><Badge><span className="h-2 w-2 rounded-full" style={{ background: stage.color }} />{stage.name}</Badge></td>
                <td className="px-3 py-2 text-right font-medium">{fmtEUR(o.value)}</td>
                <td className="px-3 py-2">{o.owner_name ?? <span className="text-muted">—</span>}</td>
                <td className="px-3 py-2">{label(SOURCE_LABELS, o.source)}</td>
                <td className="px-3 py-2">{o.lead_score ?? "—"}</td>
                <td className={`px-3 py-2 ${o.overdue ? "font-semibold text-red-600" : ""}`}>{fmtRelativeDays(o.days_in_stage)}</td>
                <td className="px-3 py-2 text-xs">{o.next_action ? `${o.next_action}${o.next_action_at ? ` · ${fmtDate(o.next_action_at)}` : ""}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <div className="p-8 text-center text-sm text-muted">Sem oportunidades com os filtros atuais.</div>}
      </div>
      <Dialog
        open={!!preview}
        onOpenChange={(o) => !o && setPreview(null)}
        title={`Mover para "${preview?.to_stage}"`}
        description={`${preview?.movable ?? 0} serão movidas${preview?.skipped ? `, ${preview.skipped} serão ignoradas` : ""}. Confirme para aplicar.`}
        wide
        footer={
          <>
            <Button variant="ghost" onClick={() => setPreview(null)}>Cancelar</Button>
            <Button loading={busy} disabled={!preview?.movable} onClick={confirm}>Confirmar movimentação</Button>
          </>
        }
      >
        <Field label="Pré-visualização">
          <div className="max-h-72 overflow-y-auto rounded-lg border">
            {preview?.preview.map((p) => (
              <div key={p.id} className="flex items-center gap-2 border-b px-3 py-1.5 text-sm last:border-0">
                <span className="truncate">{p.title}</span>
                <span className="text-xs text-muted">({p.from_stage})</span>
                <span className={`ml-auto text-xs ${p.problem ? "text-red-600" : "text-green-600"}`}>{p.problem ?? "OK"}</span>
              </div>
            ))}
          </div>
        </Field>
      </Dialog>
    </Card>
  );
}
