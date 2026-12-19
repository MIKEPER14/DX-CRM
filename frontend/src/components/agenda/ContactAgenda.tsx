import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, CalendarPlus, CheckSquare, Plus } from "lucide-react";
import { Badge, Button, Empty, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { lisbonTime } from "@/lib/datetime";
import type { Meeting, Task, TaskList as TaskListT } from "@/lib/types";
import { useSession } from "@/state/session";
import { MEETING_STATUS_CLASS, MEETING_STATUS_LABELS, MeetingDialog, TaskDialog } from "./AgendaDialogs";
import { TaskList } from "./TaskList";

/** Separadores "Tarefas" e "Reuniões" da ficha do contacto. */
export function ContactAgenda({ kind, contactId, contactName, opportunityId }: { kind: "tasks" | "meetings"; contactId: string; contactName: string; opportunityId?: string | null }) {
  const { canWrite } = useSession();
  const link = { contactId, contactName, opportunityId: opportunityId ?? null };
  const [taskDlg, setTaskDlg] = useState<{ open: boolean; task: Task | null }>({ open: false, task: null });
  const [meetDlg, setMeetDlg] = useState<{ open: boolean; meeting: Meeting | null }>({ open: false, meeting: null });
  const { data: tasks, isLoading: l1 } = useQuery({
    queryKey: ["contact-tasks", contactId],
    queryFn: () => api<TaskListT>("/tasks", { query: { contact_id: contactId, page_size: 200 } }),
    enabled: kind === "tasks",
  });
  const { data: meetings, isLoading: l2 } = useQuery({
    queryKey: ["contact-meetings", contactId],
    queryFn: () => api<Meeting[]>("/meetings", { query: { contact_id: contactId } }),
    enabled: kind === "meetings",
  });

  if (kind === "tasks") {
    return (
      <div className="space-y-3">
        {canWrite && <div className="flex justify-end"><Button size="sm" onClick={() => setTaskDlg({ open: true, task: null })}><Plus className="h-4 w-4" /> Nova tarefa</Button></div>}
        {l1 ? <Spinner /> : !tasks?.items.length ? (
          <Empty title="Sem tarefas" icon={<CheckSquare className="h-8 w-8" />}>As tarefas e lembretes associados a este contacto aparecem aqui.</Empty>
        ) : (
          <TaskList tasks={tasks.items} compact onOpen={(t) => setTaskDlg({ open: true, task: t })} />
        )}
        <TaskDialog open={taskDlg.open} task={taskDlg.task} link={link} onOpenChange={(o) => setTaskDlg((d) => ({ ...d, open: o }))} />
      </div>
    );
  }
  const sorted = [...(meetings ?? [])].sort((a, b) => b.starts_at.localeCompare(a.starts_at));
  return (
    <div className="space-y-3">
      {canWrite && <div className="flex justify-end"><Button size="sm" onClick={() => setMeetDlg({ open: true, meeting: null })}><CalendarPlus className="h-4 w-4" /> Agendar reunião</Button></div>}
      {l2 ? <Spinner /> : !sorted.length ? (
        <Empty title="Sem reuniões" icon={<CalendarClock className="h-8 w-8" />}>As reuniões agendadas com este contacto aparecem aqui.</Empty>
      ) : (
        <ul className="divide-y rounded-xl border">
          {sorted.map((m) => (
            <li key={m.id}>
              <button onClick={() => setMeetDlg({ open: true, meeting: m })} className="flex w-full items-center gap-3 px-3 py-2.5 text-left hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium">{m.title}</div>
                  <div className="text-xs text-muted">{fmtDateTime(m.starts_at)}–{lisbonTime(m.ends_at)}{m.location ? ` · ${m.location}` : ""}{m.owner_name ? ` · ${m.owner_name}` : ""}</div>
                  {m.outcome && <div className="mt-1 line-clamp-2 text-xs">{m.outcome}</div>}
                </div>
                <Badge className={MEETING_STATUS_CLASS[m.status]}>{MEETING_STATUS_LABELS[m.status]}</Badge>
              </button>
            </li>
          ))}
        </ul>
      )}
      <MeetingDialog open={meetDlg.open} meeting={meetDlg.meeting} link={link} onOpenChange={(o) => setMeetDlg((d) => ({ ...d, open: o }))} />
    </div>
  );
}
