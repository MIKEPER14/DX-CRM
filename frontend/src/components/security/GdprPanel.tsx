import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button, Dialog, Field, Input, Textarea } from "@/components/ui";
import { apiDownload, api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

/** Direitos dos titulares (RGPD) na ficha do contacto: exportar e eliminar dados pessoais. Só administradores. */
export function GdprPanel({ contactId, anonymizedAt, onErased }: { contactId: string; anonymizedAt?: string | null; onErased?: () => void }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const erase = useMutation({
    mutationFn: () => api<{ counts: Record<string, number> }>(`/privacy/contacts/${contactId}/erase`, { method: "POST", body: { reason, confirm } }),
    onSuccess: () => {
      toast.success("Dados pessoais eliminados. O contacto ficou anonimizado.");
      setOpen(false);
      qc.invalidateQueries();
      onErased?.();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const exportData = async () => {
    setBusy(true);
    try {
      await apiDownload(`/privacy/contacts/${contactId}/export`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  if (anonymizedAt)
    return (
      <div className="rounded-xl border p-4 text-sm">
        <div className="font-medium">Dados pessoais eliminados</div>
        <p className="mt-1 text-muted">Este contacto foi anonimizado a {fmtDateTime(anonymizedAt)} (RGPD). Os valores comerciais mantêm-se nos relatórios.</p>
      </div>
    );
  return (
    <div className="rounded-xl border p-4">
      <div className="text-sm font-medium">Direitos do titular (RGPD)</div>
      <p className="mt-1 text-sm text-muted">
        Exportar entrega todos os dados guardados sobre esta pessoa num ficheiro JSON. Eliminar apaga nome, contactos, mensagens, notas e ficheiros e
        anonimiza o histórico; as oportunidades e os valores mantêm-se sem identificar a pessoa.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant="outline" loading={busy} onClick={exportData}><Download className="h-4 w-4" /> Exportar dados (RGPD)</Button>
        <Button size="sm" variant="danger" onClick={() => setOpen(true)}><Trash2 className="h-4 w-4" /> Eliminar dados pessoais</Button>
      </div>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Eliminar os dados pessoais deste contacto?"
        description="Operação irreversível. Fica registada no registo de eliminações (sem os dados apagados)."
        footer={<><Button variant="ghost" onClick={() => setOpen(false)}>Cancelar</Button>
          <Button variant="danger" disabled={reason.trim().length < 3 || confirm.trim().toUpperCase() !== "ELIMINAR"} loading={erase.isPending} onClick={() => erase.mutate()}>Eliminar definitivamente</Button></>}
      >
        <div className="space-y-3">
          <Field label="Motivo"><Textarea value={reason} placeholder="Ex.: pedido do titular por email de 21/12/2026" onChange={(e) => setReason(e.target.value)} /></Field>
          <Field label="Escreva ELIMINAR para confirmar"><Input value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
        </div>
      </Dialog>
    </div>
  );
}
