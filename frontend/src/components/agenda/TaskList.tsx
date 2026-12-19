import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Repeat } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { Task } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";
import { PRIORITY_CLASS, PRIORITY_LABELS, RECURRENCE_LABELS, TASK_TYPE_LABELS } from "./AgendaDialogs";

/** Lista de tarefas com conclusão rápida (caixa de verificação). */
export function TaskList({ tasks, onOpen, onOpenContact, compact }: { tasks: Task[]; onOpen: (t: Task) => void; onOpenContact?: (contactId: string) => void; compact?: boolean }) {
  const qc = useQueryClient();
  const { canWrite } = useSession();
  const toggle = useMutation({
    mutationFn: (t: Task): Promise<Task & { next?: Task | null }> =>
      t.status === "concluida"
        ? api<Task>(`/tasks/${t.id}`, { method: "PATCH", body: { status: "pendente" } })
        : api<Task & { next: Task | null }>(`/tasks/${t.id}/complete`, { method: "POST" }),
    onSuccess: (r: Task & { next?: Task | null }) => {
      for (const k of ["tasks", "contact-tasks", "summary", "agenda-widget", "history"]) qc.invalidateQueries({ queryKey: [k] });
      if (r.next) toast.success(`Tarefa concluída. Próxima ocorrência: ${fmtDateTime(r.next.due_at)}.`);
      else toast.success(r.status === "concluida" ? "Tarefa concluída." : "Tarefa reaberta.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <ul className="divide-y rounded-xl border">
      {tasks.map((t) => {
        const done = t.status === "concluida";
        return (
          <li key={t.id} className={cn("flex items-start gap-3 px-3 py-2.5", done && "opacity-60")}>
            <button
              type="button"
              disabled={!canWrite || t.status === "cancelada" || toggle.isPending}
              onClick={() => toggle.mutate(t)}
              aria-label={done ? `Reabrir tarefa ${t.title}` : `Concluir tarefa ${t.title}`}
              className={cn(
                "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border-2 transition",
                done ? "border-green-600 bg-green-600 text-white" : "border-[var(--border)] hover:border-brand",
              )}
            >
              {done && <Check className="h-3.5 w-3.5" />}
            </button>
            <button type="button" onClick={() => onOpen(t)} className="min-w-0 flex-1 text-left">
              <div className={cn("truncate text-sm font-medium", done && "line-through")}>{t.title}</div>
              <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                <span>{TASK_TYPE_LABELS[t.type]}</span>
                {t.due_at && (
                  <span className={cn(t.overdue && "inline-flex items-center gap-0.5 font-medium text-red-600")}>
                    {t.overdue && <AlertTriangle className="h-3 w-3" />}
                    {fmtDateTime(t.due_at)}
                  </span>
                )}
                {t.recurrence && <span className="inline-flex items-center gap-0.5"><Repeat className="h-3 w-3" />{RECURRENCE_LABELS[t.recurrence]}</span>}
                {!compact && t.owner_name && <span>· {t.owner_name}</span>}
                {!compact && t.opportunity_title && <span className="truncate">· {t.opportunity_title}</span>}
              </div>
            </button>
            {!compact && t.contact_id && onOpenContact && (
              <button type="button" onClick={() => onOpenContact(t.contact_id!)} className="hidden shrink-0 text-xs text-brand hover:underline sm:block">
                {t.contact_name}
              </button>
            )}
            <Badge className={PRIORITY_CLASS[t.priority]}>{PRIORITY_LABELS[t.priority]}</Badge>
            {t.is_demo && <Badge className="bg-brand/15 text-brand-600 dark:text-brand">DEMO</Badge>}
          </li>
        );
      })}
    </ul>
  );
}
