import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarArrowDown, ExternalLink, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button, Dialog, Field, Input, Select, Textarea } from "@/components/ui";
import { api, apiDownload, ApiError } from "@/lib/api";
import { fromLisbonInput, toLisbonInput } from "@/lib/datetime";
import { useTenantUsers } from "@/lib/hooks";
import type { Contact, Meeting, MeetingStatus, Opportunity, Priority, Recurrence, Task, TaskType } from "@/lib/types";
import { useSession } from "@/state/session";
import { MeetingAi } from "@/components/ai/MeetingAi";

export const TASK_TYPE_LABELS: Record<TaskType, string> = { tarefa: "Tarefa", chamada: "Chamada", email: "Email", lembrete: "Lembrete" };
export const PRIORITY_LABELS: Record<Priority, string> = { baixa: "Baixa", media: "Média", alta: "Alta" };
export const RECURRENCE_LABELS: Record<Recurrence, string> = { daily: "Diária", weekly: "Semanal", monthly: "Mensal" };
export const MEETING_STATUS_LABELS: Record<MeetingStatus, string> = { agendada: "Agendada", realizada: "Realizada", cancelada: "Cancelada", falta: "Não compareceu" };
export const PRIORITY_CLASS: Record<Priority, string> = {
  baixa: "bg-black/5 text-muted dark:bg-white/10",
  media: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
  alta: "bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300",
};
export const MEETING_STATUS_CLASS: Record<MeetingStatus, string> = {
  agendada: "bg-brand/15 text-brand-600 dark:text-brand",
  realizada: "bg-green-100 text-green-700 dark:bg-green-500/15 dark:text-green-300",
  cancelada: "bg-black/5 text-muted line-through dark:bg-white/10",
  falta: "bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300",
};

export interface LinkTarget {
  contactId: string;
  contactName: string;
  opportunityId?: string | null;
}

/** Escolha de contacto (pesquisa) e, opcionalmente, de uma das suas oportunidades. */
function ContactPicker({ value, onChange, disabled }: { value: LinkTarget | null; onChange: (v: LinkTarget | null) => void; disabled?: boolean }) {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);
  const { data: results } = useQuery({
    queryKey: ["contact-pick", debounced],
    queryFn: () => api<{ items: Contact[] }>("/contacts", { query: { search: debounced, page_size: 8 } }),
    enabled: debounced.length >= 2 && !value,
  });
  const { data: detail } = useQuery({
    queryKey: ["contact", value?.contactId],
    queryFn: () => api<{ opportunities: Opportunity[] }>(`/contacts/${value!.contactId}`),
    enabled: !!value?.contactId,
  });
  if (value) {
    const opps = detail?.opportunities ?? [];
    return (
      <div className="space-y-2">
        <div className="flex items-center justify-between rounded-lg border px-3 py-2 text-sm">
          <span className="truncate font-medium">{value.contactName}</span>
          {!disabled && (
            <button type="button" onClick={() => onChange(null)} className="rounded p-0.5 text-muted hover:bg-black/5" aria-label="Remover contacto">
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        {opps.length > 0 && (
          <Select aria-label="Oportunidade" disabled={disabled} value={value.opportunityId ?? ""} onChange={(e) => onChange({ ...value, opportunityId: e.target.value || null })}>
            <option value="">Sem oportunidade associada</option>
            {opps.map((o) => (
              <option key={o.id} value={o.id}>{o.title}</option>
            ))}
          </Select>
        )}
      </div>
    );
  }
  return (
    <div className="relative">
      <Input placeholder="Pesquisar contacto (nome, email, telefone)…" value={q} disabled={disabled} onChange={(e) => setQ(e.target.value)} />
      {debounced.length >= 2 && results && (
        <ul className="absolute z-10 mt-1 max-h-56 w-full overflow-y-auto rounded-lg border surface p-1 shadow-lg">
          {results.items.length === 0 && <li className="px-2 py-1.5 text-sm text-muted">Sem resultados.</li>}
          {results.items.map((c) => (
            <li key={c.id}>
              <button type="button" className="w-full rounded px-2 py-1.5 text-left text-sm hover:bg-black/5 dark:hover:bg-white/10" onClick={() => { onChange({ contactId: c.id, contactName: c.full_name }); setQ(""); }}>
                <span className="font-medium">{c.full_name}</span>
                <span className="ml-2 text-xs text-muted">{c.email ?? c.phone ?? ""}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function OwnerSelect({ value, onChange, disabled }: { value: string; onChange: (v: string) => void; disabled?: boolean }) {
  const { isAdmin, me } = useSession();
  const { data: users } = useTenantUsers(isAdmin);
  if (!isAdmin) {
    return <Input value={value ? me?.name ?? "Eu" : "Sem responsável"} disabled />;
  }
  return (
    <Select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      <option value="">Sem responsável</option>
      {users?.map((u) => (
        <option key={u.id} value={u.id}>{u.name}</option>
      ))}
    </Select>
  );
}

const invalidateAgenda = (qc: ReturnType<typeof useQueryClient>) => {
  for (const k of ["tasks", "meetings", "summary", "contact-tasks", "contact-meetings", "agenda-widget", "history"]) qc.invalidateQueries({ queryKey: [k] });
};

// ---------------------------------------------------------------- Tarefa

export function TaskDialog({ open, onOpenChange, task, link, defaultDue }: { open: boolean; onOpenChange: (o: boolean) => void; task?: Task | null; link?: LinkTarget | null; defaultDue?: string }) {
  const qc = useQueryClient();
  const { canWrite, me, isAdmin } = useSession();
  const editing = !!task;
  const init = useMemo(
    () => ({
      title: task?.title ?? "",
      description: task?.description ?? "",
      type: (task?.type ?? "tarefa") as TaskType,
      priority: (task?.priority ?? "media") as Priority,
      due: task ? toLisbonInput(task.due_at) : defaultDue ?? "",
      owner: task ? task.owner_id ?? "" : isAdmin ? "" : me?.id ?? "",
      recurrence: (task?.recurrence ?? "") as Recurrence | "",
      until: task?.recurrence_until ?? "",
      link: task?.contact_id ? { contactId: task.contact_id, contactName: task.contact_name ?? "Contacto", opportunityId: task.opportunity_id } : link ?? null,
    }),
    [task, link, defaultDue, isAdmin, me],
  );
  const [f, setF] = useState(init);
  useEffect(() => { if (open) setF(init); }, [open, init]);

  const save = useMutation({
    mutationFn: () => {
      const due = f.due ? fromLisbonInput(f.due) : null;
      if (editing) {
        return api<Task>(`/tasks/${task!.id}`, {
          method: "PATCH",
          body: {
            title: f.title, description: f.description || null, type: f.type, priority: f.priority,
            ...(due ? { due_at: due } : { clear_due: true }),
            ...(isAdmin ? (f.owner ? { owner_id: f.owner } : { clear_owner: true }) : {}),
            ...(f.recurrence ? { recurrence: f.recurrence, recurrence_until: f.until || null } : { clear_recurrence: true }),
          },
        });
      }
      return api<Task>("/tasks", {
        method: "POST",
        body: {
          title: f.title, description: f.description || null, type: f.type, priority: f.priority, due_at: due,
          owner_id: f.owner || null, contact_id: f.link?.contactId ?? null, opportunity_id: f.link?.opportunityId ?? null,
          recurrence: f.recurrence || null, recurrence_until: f.recurrence && f.until ? f.until : null,
        },
      });
    },
    onSuccess: () => {
      invalidateAgenda(qc);
      toast.success(editing ? "Tarefa atualizada." : "Tarefa criada.");
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => api(`/tasks/${task!.id}`, { method: "DELETE" }),
    onSuccess: () => {
      invalidateAgenda(qc);
      toast.success("Tarefa eliminada.");
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const ro = !canWrite;
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? "Editar tarefa" : "Nova tarefa"}
      footer={
        <>
          {editing && canWrite && (
            <Button variant="ghost" className="mr-auto text-red-600" onClick={() => remove.mutate()} loading={remove.isPending}>
              <Trash2 className="h-4 w-4" /> Eliminar
            </Button>
          )}
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancelar</Button>
          {canWrite && <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!f.title.trim() || (!!f.recurrence && !f.due)}>Guardar</Button>}
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Título" className="sm:col-span-2"><Input value={f.title} disabled={ro} maxLength={200} onChange={(e) => setF({ ...f, title: e.target.value })} autoFocus /></Field>
        <Field label="Tipo">
          <Select value={f.type} disabled={ro} onChange={(e) => setF({ ...f, type: e.target.value as TaskType })}>
            {Object.entries(TASK_TYPE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
        <Field label="Prioridade">
          <Select value={f.priority} disabled={ro} onChange={(e) => setF({ ...f, priority: e.target.value as Priority })}>
            {Object.entries(PRIORITY_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
        <Field label="Data limite (hora de Lisboa)"><Input type="datetime-local" value={f.due} disabled={ro} onChange={(e) => setF({ ...f, due: e.target.value })} /></Field>
        <Field label="Responsável"><OwnerSelect value={f.owner} disabled={ro} onChange={(v) => setF({ ...f, owner: v })} /></Field>
        <Field label="Repetir" hint={f.recurrence ? "Ao concluir, é criada a próxima ocorrência." : undefined}>
          <Select value={f.recurrence} disabled={ro} onChange={(e) => setF({ ...f, recurrence: e.target.value as Recurrence | "" })}>
            <option value="">Não repetir</option>
            {Object.entries(RECURRENCE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
        {f.recurrence && <Field label="Repetir até (opcional)"><Input type="date" value={f.until} disabled={ro} onChange={(e) => setF({ ...f, until: e.target.value })} /></Field>}
        <Field label="Contacto e oportunidade" className="sm:col-span-2">
          <ContactPicker value={f.link} disabled={ro || editing} onChange={(v) => setF({ ...f, link: v })} />
        </Field>
        <Field label="Descrição" className="sm:col-span-2"><Textarea rows={3} value={f.description} disabled={ro} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        {f.recurrence && !f.due && <p className="text-xs text-red-600 sm:col-span-2">Uma tarefa recorrente precisa de data limite.</p>}
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------- Reunião

export function MeetingDialog({ open, onOpenChange, meeting, link, defaultStart }: { open: boolean; onOpenChange: (o: boolean) => void; meeting?: Meeting | null; link?: LinkTarget | null; defaultStart?: string }) {
  const qc = useQueryClient();
  const { canWrite, isAdmin, me, hasModule } = useSession();
  const editing = !!meeting;
  const init = useMemo(() => {
    const start = meeting ? toLisbonInput(meeting.starts_at) : defaultStart ?? "";
    const dur = meeting ? Math.round((new Date(meeting.ends_at).getTime() - new Date(meeting.starts_at).getTime()) / 60000) : 60;
    return {
      title: meeting?.title ?? "",
      start,
      duration: String(dur),
      location: meeting?.location ?? "",
      url: meeting?.meeting_url ?? "",
      description: meeting?.description ?? "",
      status: (meeting?.status ?? "agendada") as MeetingStatus,
      outcome: meeting?.outcome ?? "",
      owner: meeting ? meeting.owner_id ?? "" : me?.id ?? "",
      link: meeting?.contact_id ? { contactId: meeting.contact_id, contactName: meeting.contact_name ?? "Contacto", opportunityId: meeting.opportunity_id } : link ?? null,
    };
  }, [meeting, link, defaultStart, me]);
  const [f, setF] = useState(init);
  useEffect(() => { if (open) setF(init); }, [open, init]);

  const save = useMutation({
    mutationFn: () => {
      const starts = fromLisbonInput(f.start);
      if (!starts) throw new ApiError(422, "Indique a data e hora de início.", null);
      const ends = new Date(new Date(starts).getTime() + Number(f.duration) * 60000).toISOString();
      const common = { title: f.title, description: f.description || null, location: f.location || null, meeting_url: f.url || null, starts_at: starts, ends_at: ends };
      if (editing) {
        return api<Meeting>(`/meetings/${meeting!.id}`, {
          method: "PATCH",
          body: { ...common, status: f.status, outcome: f.outcome || null, ...(isAdmin ? (f.owner ? { owner_id: f.owner } : { clear_owner: true }) : {}) },
        });
      }
      return api<Meeting>("/meetings", {
        method: "POST",
        body: { ...common, owner_id: f.owner || null, contact_id: f.link?.contactId ?? null, opportunity_id: f.link?.opportunityId ?? null },
      });
    },
    onSuccess: () => {
      invalidateAgenda(qc);
      toast.success(editing ? "Reunião atualizada." : "Reunião agendada.");
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => api(`/meetings/${meeting!.id}`, { method: "DELETE" }),
    onSuccess: () => {
      invalidateAgenda(qc);
      toast.success("Reunião eliminada.");
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const ro = !canWrite;
  const urlOk = !f.url || /^https?:\/\//i.test(f.url);
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title={editing ? "Reunião" : "Agendar reunião"}
      footer={
        <>
          {editing && canWrite && (
            <Button variant="ghost" className="mr-auto text-red-600" onClick={() => remove.mutate()} loading={remove.isPending}>
              <Trash2 className="h-4 w-4" /> Eliminar
            </Button>
          )}
          {editing && (
            <Button variant="secondary" onClick={() => apiDownload(`/meetings/${meeting!.id}/ics`).catch((e: ApiError) => toast.error(e.message))}>
              <CalendarArrowDown className="h-4 w-4" /> Adicionar ao calendário (.ics)
            </Button>
          )}
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancelar</Button>
          {canWrite && <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!f.title.trim() || !f.start || !urlOk}>Guardar</Button>}
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Título" className="sm:col-span-2"><Input value={f.title} disabled={ro} maxLength={200} onChange={(e) => setF({ ...f, title: e.target.value })} autoFocus /></Field>
        <Field label="Início (hora de Lisboa)"><Input type="datetime-local" value={f.start} disabled={ro} onChange={(e) => setF({ ...f, start: e.target.value })} /></Field>
        <Field label="Duração">
          <Select value={f.duration} disabled={ro} onChange={(e) => setF({ ...f, duration: e.target.value })}>
            {[15, 30, 45, 60, 90, 120, 180, 240].map((m) => <option key={m} value={m}>{m < 60 ? `${m} min` : `${m / 60} h`.replace(".", ",")}</option>)}
            {![15, 30, 45, 60, 90, 120, 180, 240].includes(Number(f.duration)) && <option value={f.duration}>{f.duration} min</option>}
          </Select>
        </Field>
        <Field label="Local"><Input value={f.location} disabled={ro} maxLength={300} placeholder="Escritório, videochamada…" onChange={(e) => setF({ ...f, location: e.target.value })} /></Field>
        <Field label="Ligação da videochamada" hint={urlOk ? undefined : "Tem de começar por http:// ou https://"}>
          <div className="flex gap-1">
            <Input value={f.url} disabled={ro} maxLength={500} placeholder="https://…" onChange={(e) => setF({ ...f, url: e.target.value })} />
            {f.url && urlOk && (
              <a href={f.url} target="_blank" rel="noopener noreferrer" className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border" aria-label="Abrir ligação"><ExternalLink className="h-4 w-4" /></a>
            )}
          </div>
        </Field>
        <Field label="Responsável"><OwnerSelect value={f.owner} disabled={ro} onChange={(v) => setF({ ...f, owner: v })} /></Field>
        {editing && (
          <Field label="Estado">
            <Select value={f.status} disabled={ro} onChange={(e) => setF({ ...f, status: e.target.value as MeetingStatus })}>
              {Object.entries(MEETING_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Contacto e oportunidade" className="sm:col-span-2">
          <ContactPicker value={f.link} disabled={ro || editing} onChange={(v) => setF({ ...f, link: v })} />
        </Field>
        <Field label="Descrição / agenda" className="sm:col-span-2"><Textarea rows={3} value={f.description} disabled={ro} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        {editing && <Field label="Resumo / resultado da reunião" className="sm:col-span-2"><Textarea rows={3} value={f.outcome} disabled={ro} onChange={(e) => setF({ ...f, outcome: e.target.value })} /></Field>}
        {editing && hasModule("ia") && (
          <MeetingAi meetingId={meeting!.id} hasNotes={`${meeting!.description ?? ""}${meeting!.outcome ?? ""}`.trim().length >= 20} />
        )}
      </div>
    </Dialog>
  );
}
