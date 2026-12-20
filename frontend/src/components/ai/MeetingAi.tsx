import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui";
import { aiReady, useAiStatus, type SuggestionT } from "@/lib/ai";
import { api, ApiError } from "@/lib/api";
import { useSession } from "@/state/session";
import { SuggestionCard } from "./SuggestionCard";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const AGENDA_KEYS = ["tasks", "meetings", "summary", "contact-tasks", "contact-meetings", "agenda-widget", "history"].map((k) => [k]);

/** Resumo de uma reunião a partir das notas já guardadas, com decisões e próximos passos para rever. */
export function MeetingAi({ meetingId, hasNotes }: { meetingId: string; hasNotes: boolean }) {
  const { canWrite } = useSession();
  const qc = useQueryClient();
  const status = useAiStatus();
  const ready = aiReady(status.data);
  const key = ["ai-suggestions", "meeting", meetingId];
  const list = useQuery({ queryKey: key, queryFn: () => api<SuggestionT[]>("/ai/suggestions", { query: { meeting_id: meetingId } }) });
  const gen = useMutation({
    mutationFn: () => api<SuggestionT>(`/ai/meetings/${meetingId}/summary`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errMsg(e)),
  });
  const latest = (list.data ?? []).find((s) => s.kind === "meeting_summary" && (s.status === "draft" || s.status === "applied"));
  return (
    <div className="space-y-2 sm:col-span-2">
      {canWrite && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={!ready || !hasNotes} loading={gen.isPending} onClick={() => gen.mutate()}>
            <Sparkles className="h-3.5 w-3.5" /> Resumir com IA
          </Button>
          <span className="text-xs text-muted">
            {!ready ? "IA indisponível." : hasNotes ? "Usa a descrição e o resultado já guardados." : "Guarde primeiro as notas da reunião."}
          </span>
        </div>
      )}
      {latest && (
        <SuggestionCard
          s={latest}
          invalidate={[key, ...AGENDA_KEYS]}
          actions={[
            { action: "save_meeting", label: "Guardar no resultado", primary: true },
            ...((latest.data?.proximos_passos ?? []).length ? [{ action: "create_tasks" as const, label: "Criar tarefas dos próximos passos" }] : []),
          ]}
        />
      )}
    </div>
  );
}
