import { useEffect, useState } from "react";
import { Button, Dialog } from "@/components/ui";
import { ROLE_LABELS } from "@/lib/format";
import { useTenantUsers } from "@/lib/hooks";
import type { Pipeline } from "@/lib/types";

/** Permissões do funil: toda a equipa ou apenas utilizadores escolhidos (administradores veem sempre). */
export function PipelinePermissionsDialog({ open, onOpenChange, pipeline, onSave, busy }: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  pipeline?: Pipeline;
  onSave: (ids: string[]) => void;
  busy?: boolean;
}) {
  const { data: users } = useTenantUsers(open);
  const [mode, setMode] = useState<"all" | "some">("all");
  const [sel, setSel] = useState<string[]>([]);
  useEffect(() => {
    if (!open) return;
    const ids = pipeline?.allowed_user_ids ?? [];
    setMode(ids.length ? "some" : "all");
    setSel(ids);
  }, [open, pipeline]);
  const team = (users ?? []).filter((u) => u.role === "sales" || u.role === "viewer");
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Permissões · ${pipeline?.name ?? ""}`}
      description="Os administradores e gestores de conta veem sempre todos os funis. Aqui define que comerciais e utilizadores de consulta acedem a este funil e às suas oportunidades."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={busy} disabled={mode === "some" && sel.length === 0} onClick={() => onSave(mode === "all" ? [] : sel)}>Guardar</Button>
        </>
      }
    >
      <div className="space-y-3 text-sm">
        <label className="flex items-center gap-2"><input type="radio" className="accent-[#FF6600]" checked={mode === "all"} onChange={() => setMode("all")} /> Toda a equipa da empresa</label>
        <label className="flex items-center gap-2"><input type="radio" className="accent-[#FF6600]" checked={mode === "some"} onChange={() => setMode("some")} /> Apenas os utilizadores selecionados</label>
        {mode === "some" && (
          <div className="max-h-64 space-y-1 overflow-y-auto rounded-xl border p-2">
            {team.length === 0 && <p className="p-2 text-muted">Não há comerciais nem utilizadores de consulta nesta empresa.</p>}
            {team.map((u) => (
              <label key={u.id} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-black/[0.03] dark:hover:bg-white/[0.05]">
                <input type="checkbox" className="accent-[#FF6600]" checked={sel.includes(u.id)} onChange={() => setSel(sel.includes(u.id) ? sel.filter((x) => x !== u.id) : [...sel, u.id])} />
                <span className="flex-1">{u.name}</span>
                <span className="text-xs text-muted">{ROLE_LABELS[u.role]}</span>
              </label>
            ))}
          </div>
        )}
      </div>
    </Dialog>
  );
}
