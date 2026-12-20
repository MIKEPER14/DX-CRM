import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Badge, Dialog, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import type { Stage } from "@/lib/types";
import type { WorkflowT } from "@/lib/workflows";
import { Templates } from "@/pages/Workflows";

/** Automações e alertas associados a uma coluna do Kanban (workflows filtrados pela coluna). */
export function StageAutomationsDialog({ stage, onClose }: { stage: Stage | null; onClose: () => void }) {
  const list = useQuery({
    queryKey: ["workflows", "stage", stage?.id],
    queryFn: () => api<WorkflowT[]>("/workflows", { query: { stage_id: stage!.id } }),
    enabled: !!stage,
  });
  return (
    <Dialog
      open={!!stage}
      onOpenChange={(o) => !o && onClose()}
      title={`Automações da coluna «${stage?.name ?? ""}»`}
      description={`Workflows que reagem a esta coluna. ${stage?.max_days ? `Tempo máximo definido: ${stage.max_days} dia(s).` : "Defina um tempo máximo na coluna para usar o alerta de cartões parados."}`}
      wide
    >
      <div className="space-y-4">
        {list.isLoading ? (
          <Spinner />
        ) : list.data?.length ? (
          <div className="divide-y rounded-lg border">
            {list.data.map((w) => (
              <Link key={w.id} to={`/workflows/${w.id}`} className="flex items-center gap-2 px-3 py-2 text-sm hover:bg-black/[0.03]">
                <span className="flex-1 font-medium">{w.name}</span>
                <Badge>{w.trigger_label}</Badge>
                <Badge className={w.enabled ? "bg-emerald-500/15 text-emerald-700" : ""}>{w.enabled ? "Ativo" : "Inativo"}</Badge>
                <Badge className={w.mode === "live" ? "bg-brand/15 text-brand" : "bg-amber-500/15 text-amber-700"}>{w.mode === "live" ? "Produção" : "Teste"}</Badge>
              </Link>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted">Esta coluna ainda não tem automações.</p>
        )}
        <div>
          <h4 className="mb-2 text-sm font-semibold">Adicionar a partir de um modelo</h4>
          {stage && <Templates only={["coluna_entrada_tarefa", "coluna_tempo_excedido"]} stageId={stage.id} compact />}
        </div>
      </div>
    </Dialog>
  );
}
