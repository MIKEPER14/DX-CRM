import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Button, Spinner } from "@/components/ui";
import { aiReady, useAiStatus, type SuggestionT } from "@/lib/ai";
import { api, ApiError } from "@/lib/api";
import { useSession } from "@/state/session";
import { SuggestionCard, type SuggestionAction } from "./SuggestionCard";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");

/** Separador IA da ficha do contacto: resumo comercial e sugestão de follow-up, sempre com revisão humana. */
export function ContactAi({ contactId }: { contactId: string }) {
  const { canWrite, hasModule } = useSession();
  const qc = useQueryClient();
  const status = useAiStatus();
  const ready = aiReady(status.data);
  const key = ["ai-suggestions", "contact", contactId];
  const list = useQuery({ queryKey: key, queryFn: () => api<SuggestionT[]>("/ai/suggestions", { query: { contact_id: contactId } }) });
  const gen = useMutation({
    mutationFn: (kind: "summary" | "followup") => api<SuggestionT>(`/ai/contacts/${contactId}/${kind}`, { method: "POST", body: {} }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errMsg(e)),
  });
  const actionsFor = (s: SuggestionT): { action: SuggestionAction; label: string; primary?: boolean }[] =>
    s.kind === "followup"
      ? [
          ...(hasModule("tarefas") ? [{ action: "create_task" as const, label: "Criar tarefa", primary: true }] : []),
          { action: "save_notes", label: "Guardar nas notas" },
        ]
      : [{ action: "save_notes", label: "Guardar nas notas", primary: true }];
  const items = (list.data ?? []).filter((s) => s.kind === "contact_summary" || s.kind === "followup");
  return (
    <div className="space-y-3 rounded-xl border border-violet-500/30 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Sparkles className="h-4 w-4 text-violet-600" />
        <span className="font-medium">Assistente de IA</span>
        {canWrite && (
          <div className="ml-auto flex gap-2">
            <Button size="sm" variant="outline" disabled={!ready} loading={gen.isPending && gen.variables === "summary"} onClick={() => gen.mutate("summary")}>
              <FileText className="h-3.5 w-3.5" /> Resumir contacto
            </Button>
            <Button size="sm" disabled={!ready} loading={gen.isPending && gen.variables === "followup"} onClick={() => gen.mutate("followup")}>
              <Sparkles className="h-3.5 w-3.5" /> Sugerir follow-up
            </Button>
          </div>
        )}
      </div>
      {!status.isLoading && !ready && (
        <p className="text-xs text-muted">IA indisponível: {status.data?.error ?? "verifique a configuração em Assistente de IA."}</p>
      )}
      {list.isLoading ? (
        <Spinner />
      ) : items.length === 0 ? (
        <p className="text-sm text-muted">Gere um resumo do histórico ou uma sugestão do próximo passo. Usa apenas os dados deste contacto.</p>
      ) : (
        <div className="space-y-2">
          {items.slice(0, 6).map((s) => <SuggestionCard key={s.id} s={s} actions={actionsFor(s)} invalidate={[key, ["contact"], ["tasks"]]} />)}
        </div>
      )}
    </div>
  );
}
