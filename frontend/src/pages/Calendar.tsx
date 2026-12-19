import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarPlus, CheckSquare, ChevronLeft, ChevronRight, Plus, Video } from "lucide-react";
import { RequireTenant } from "@/components/RequireTenant";
import { MEETING_STATUS_CLASS, MEETING_STATUS_LABELS, MeetingDialog, TaskDialog } from "@/components/agenda/AgendaDialogs";
import { Badge, Button, Card, Empty, PageHeader, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { addDaysISO, lisbonDate, lisbonMinutes, lisbonTime, weekStart } from "@/lib/datetime";
import { todayLisbon } from "@/lib/format";
import type { Meeting, Task, TaskList } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

type View = "day" | "week" | "month" | "agenda";
const VIEW_LABELS: Record<View, string> = { day: "Dia", week: "Semana", month: "Mês", agenda: "Agenda" };
const WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
const HOUR_START = 7;
const HOUR_END = 21;
const HOUR_PX = 48;

const monthName = new Intl.DateTimeFormat("pt-PT", { month: "long", year: "numeric", timeZone: "UTC" });
const dayName = new Intl.DateTimeFormat("pt-PT", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const asDate = (day: string) => new Date(`${day}T12:00:00Z`);
const fmtDM = (day: string) => `${day.slice(8, 10)}/${day.slice(5, 7)}`;

function rangeFor(view: View, anchor: string): { from: string; to: string } {
  if (view === "day") return { from: anchor, to: anchor };
  if (view === "week") {
    const s = weekStart(anchor);
    return { from: s, to: addDaysISO(s, 6) };
  }
  if (view === "agenda") return { from: anchor, to: addDaysISO(anchor, 30) };
  const first = `${anchor.slice(0, 7)}-01`;
  const next = addDaysISO(first, 32).slice(0, 7) + "-01";
  const last = addDaysISO(next, -1);
  return { from: weekStart(first), to: addDaysISO(weekStart(last), 6) };
}

function shift(view: View, anchor: string, dir: 1 | -1): string {
  if (view === "day") return addDaysISO(anchor, dir);
  if (view === "week") return addDaysISO(anchor, 7 * dir);
  if (view === "agenda") return addDaysISO(anchor, 30 * dir);
  const d = asDate(`${anchor.slice(0, 7)}-01`);
  d.setUTCMonth(d.getUTCMonth() + dir);
  return d.toISOString().slice(0, 10);
}

function title(view: View, anchor: string, r: { from: string; to: string }) {
  if (view === "day") return cap(dayName.format(asDate(anchor)));
  if (view === "month") return cap(monthName.format(asDate(anchor)));
  return `${fmtDM(r.from)} – ${fmtDM(r.to)}/${r.to.slice(0, 4)}`;
}

/** Atribui colunas a reuniões sobrepostas no mesmo dia. */
function layoutDay(items: Meeting[]) {
  const sorted = [...items].sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  const cols: number[] = [];
  const out: { m: Meeting; col: number; cols: number }[] = [];
  let group: { m: Meeting; col: number }[] = [];
  let groupEnd = 0;
  const flush = () => {
    const n = Math.max(1, ...group.map((g) => g.col + 1));
    group.forEach((g) => out.push({ ...g, cols: n }));
    group = [];
    cols.length = 0;
  };
  for (const m of sorted) {
    const s = new Date(m.starts_at).getTime();
    const e = new Date(m.ends_at).getTime();
    if (group.length && s >= groupEnd) flush();
    let col = cols.findIndex((end) => end <= s);
    if (col === -1) {
      col = cols.length;
      cols.push(e);
    } else cols[col] = e;
    group.push({ m, col });
    groupEnd = Math.max(groupEnd, e);
  }
  if (group.length) flush();
  return out;
}

function CalendarInner() {
  const { tenantId, canWrite } = useSession();
  const today = todayLisbon();
  const [view, setView] = useState<View>("week");
  const [anchor, setAnchor] = useState(today);
  const [scope, setScope] = useState<"all" | "mine">("all");
  const [showTasks, setShowTasks] = useState(true);
  const [meetingDlg, setMeetingDlg] = useState<{ open: boolean; meeting: Meeting | null; start?: string }>({ open: false, meeting: null });
  const [taskDlg, setTaskDlg] = useState<{ open: boolean; task: Task | null; due?: string }>({ open: false, task: null });
  const r = rangeFor(view, anchor);

  const { data: meetings = [] } = useQuery({
    queryKey: ["meetings", tenantId, r.from, r.to, scope],
    queryFn: () => api<Meeting[]>("/meetings", { query: { date_from: r.from, date_to: r.to, scope } }),
    placeholderData: (p) => p,
  });
  const { data: taskData } = useQuery({
    queryKey: ["tasks", tenantId, "calendar", r.from, r.to, scope],
    queryFn: () => api<TaskList>("/tasks", { query: { date_from: r.from, date_to: r.to, scope, page_size: 500 } }),
    enabled: showTasks,
    placeholderData: (p) => p,
  });
  const tasks = useMemo(() => (showTasks ? (taskData?.items ?? []).filter((t) => t.status !== "cancelada") : []), [showTasks, taskData]);

  const byDay = useMemo(() => {
    const map: Record<string, { meetings: Meeting[]; tasks: Task[] }> = {};
    const get = (d: string) => (map[d] ??= { meetings: [], tasks: [] });
    meetings.forEach((m) => get(lisbonDate(m.starts_at)).meetings.push(m));
    tasks.forEach((t) => t.due_at && get(lisbonDate(t.due_at)).tasks.push(t));
    Object.values(map).forEach((v) => {
      v.meetings.sort((a, b) => a.starts_at.localeCompare(b.starts_at));
      v.tasks.sort((a, b) => (a.due_at ?? "").localeCompare(b.due_at ?? ""));
    });
    return map;
  }, [meetings, tasks]);

  const openNewMeeting = (day: string, minutes = 10 * 60) => {
    if (!canWrite) return;
    const h = String(Math.floor(minutes / 60)).padStart(2, "0");
    const m = String(minutes % 60).padStart(2, "0");
    setMeetingDlg({ open: true, meeting: null, start: `${day}T${h}:${m}` });
  };

  const MeetingChip = ({ m }: { m: Meeting }) => (
    <button
      onClick={(e) => { e.stopPropagation(); setMeetingDlg({ open: true, meeting: m }); }}
      className={cn("flex w-full items-center gap-1 truncate rounded px-1.5 py-0.5 text-left text-[11px]", MEETING_STATUS_CLASS[m.status])}
      title={`${lisbonTime(m.starts_at)} ${m.title}`}
    >
      <span className="font-semibold">{lisbonTime(m.starts_at)}</span>
      <span className="truncate">{m.title}</span>
    </button>
  );
  const TaskChip = ({ t }: { t: Task }) => (
    <button
      onClick={(e) => { e.stopPropagation(); setTaskDlg({ open: true, task: t }); }}
      className={cn(
        "flex w-full items-center gap-1 truncate rounded border px-1.5 py-0.5 text-left text-[11px]",
        t.status === "concluida" ? "text-muted line-through" : t.overdue ? "border-red-300 text-red-700 dark:text-red-300" : "",
      )}
      title={t.title}
    >
      <CheckSquare className="h-3 w-3 shrink-0" />
      <span className="truncate">{t.title}</span>
    </button>
  );

  const days = view === "day" ? [anchor] : view === "week" ? Array.from({ length: 7 }, (_, i) => addDaysISO(r.from, i)) : [];

  return (
    <div>
      <PageHeader
        title="Calendário"
        subtitle="Reuniões e tarefas da equipa (hora de Lisboa). Cada reunião pode ser exportada em .ics para o Google Calendar ou Outlook."
        actions={
          canWrite && (
            <>
              <Button variant="secondary" onClick={() => setTaskDlg({ open: true, task: null, due: `${anchor}T18:00` })}><Plus className="h-4 w-4" /> Nova tarefa</Button>
              <Button onClick={() => openNewMeeting(anchor)}><CalendarPlus className="h-4 w-4" /> Agendar reunião</Button>
            </>
          )
        }
      />
      <Card className="p-0">
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <Button variant="ghost" size="icon" onClick={() => setAnchor(shift(view, anchor, -1))} aria-label="Anterior"><ChevronLeft className="h-4 w-4" /></Button>
          <Button variant="ghost" size="icon" onClick={() => setAnchor(shift(view, anchor, 1))} aria-label="Seguinte"><ChevronRight className="h-4 w-4" /></Button>
          <Button variant="secondary" size="sm" onClick={() => setAnchor(today)}>Hoje</Button>
          <h2 className="ml-1 min-w-44 font-semibold">{title(view, anchor, r)}</h2>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={showTasks} onChange={(e) => setShowTasks(e.target.checked)} className="accent-[#FF6600]" /> Tarefas</label>
            <Select className="h-9 w-auto" value={scope} onChange={(e) => setScope(e.target.value as "all" | "mine")} aria-label="Âmbito">
              <option value="all">Toda a equipa</option>
              <option value="mine">Só as minhas</option>
            </Select>
            <div className="flex rounded-lg border p-0.5" role="tablist" aria-label="Vista do calendário">
              {(Object.keys(VIEW_LABELS) as View[]).map((v) => (
                <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)} className={cn("rounded-md px-2.5 py-1 text-sm", view === v ? "bg-brand text-white" : "text-muted hover:text-[var(--text)]")}>
                  {VIEW_LABELS[v]}
                </button>
              ))}
            </div>
          </div>
        </div>

        {view === "month" && (
          <div className="overflow-x-auto">
            <div className="grid min-w-[720px] grid-cols-7">
              {WEEKDAYS.map((w) => <div key={w} className="border-b px-2 py-1.5 text-center text-xs text-muted">{w}</div>)}
              {Array.from({ length: Math.round((asDate(r.to).getTime() - asDate(r.from).getTime()) / 86400000) + 1 }, (_, i) => addDaysISO(r.from, i)).map((d) => {
                const inMonth = d.slice(0, 7) === anchor.slice(0, 7);
                const items = byDay[d];
                const all = [...(items?.meetings.map((m) => ({ k: m.id, el: <MeetingChip m={m} /> })) ?? []), ...(items?.tasks.map((t) => ({ k: t.id, el: <TaskChip t={t} /> })) ?? [])];
                return (
                  <div key={d} onClick={() => openNewMeeting(d)} className={cn("min-h-28 cursor-pointer space-y-0.5 border-b border-r p-1", !inMonth && "bg-black/[0.02] dark:bg-white/[0.02]", d === today && "bg-brand/5")}>
                    <button onClick={(e) => { e.stopPropagation(); setAnchor(d); setView("day"); }} className={cn("mb-0.5 block w-full text-right text-xs", d === today ? "font-bold text-brand" : inMonth ? "" : "text-muted")}>{Number(d.slice(8))}</button>
                    {all.slice(0, 4).map((x) => <div key={x.k}>{x.el}</div>)}
                    {all.length > 4 && <button onClick={(e) => { e.stopPropagation(); setAnchor(d); setView("day"); }} className="text-[11px] text-muted hover:underline">+{all.length - 4} mais</button>}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {(view === "week" || view === "day") && (
          <div className="overflow-x-auto">
            <div className={cn("min-w-[720px]", view === "day" && "min-w-0")}>
              <div className="grid border-b" style={{ gridTemplateColumns: `56px repeat(${days.length}, minmax(0, 1fr))` }}>
                <div />
                {days.map((d, i) => (
                  <div key={d} className={cn("border-l px-2 py-1.5 text-center text-xs", d === today && "font-semibold text-brand")}>
                    {view === "day" ? cap(dayName.format(asDate(d))) : `${WEEKDAYS[i]} ${fmtDM(d)}`}
                  </div>
                ))}
                <div className="px-1 py-1 text-right text-[10px] text-muted">Tarefas</div>
                {days.map((d) => (
                  <div key={d} className="min-h-8 space-y-0.5 border-l p-1">
                    {byDay[d]?.tasks.map((t) => <TaskChip key={t.id} t={t} />)}
                  </div>
                ))}
              </div>
              <div className="relative grid" style={{ gridTemplateColumns: `56px repeat(${days.length}, minmax(0, 1fr))` }}>
                <div>
                  {Array.from({ length: HOUR_END - HOUR_START }, (_, h) => (
                    <div key={h} style={{ height: HOUR_PX }} className="pr-1 text-right text-[10px] text-muted">{String(HOUR_START + h).padStart(2, "0")}:00</div>
                  ))}
                </div>
                {days.map((d) => (
                  <div key={d} className={cn("relative border-l", d === today && "bg-brand/[0.03]")}>
                    {Array.from({ length: (HOUR_END - HOUR_START) * 2 }, (_, s) => (
                      <button
                        key={s}
                        type="button"
                        aria-label={`Agendar às ${String(HOUR_START + Math.floor(s / 2)).padStart(2, "0")}:${s % 2 ? "30" : "00"}`}
                        disabled={!canWrite}
                        onClick={() => openNewMeeting(d, HOUR_START * 60 + s * 30)}
                        style={{ height: HOUR_PX / 2 }}
                        className={cn("block w-full", s % 2 ? "border-b" : "border-b border-dashed border-b-[var(--border)]/50", canWrite && "hover:bg-brand/5")}
                      />
                    ))}
                    {layoutDay(byDay[d]?.meetings ?? []).map(({ m, col, cols }) => {
                      const start = Math.max(lisbonMinutes(m.starts_at), HOUR_START * 60);
                      const endDay = lisbonDate(m.ends_at) !== d ? HOUR_END * 60 : lisbonMinutes(m.ends_at);
                      const end = Math.min(Math.max(endDay, start + 20), HOUR_END * 60);
                      if (start >= HOUR_END * 60) return null;
                      return (
                        <button
                          key={m.id}
                          onClick={() => setMeetingDlg({ open: true, meeting: m })}
                          className={cn("absolute overflow-hidden rounded-md border-l-4 border-brand px-1.5 py-0.5 text-left text-[11px] shadow-sm", MEETING_STATUS_CLASS[m.status])}
                          style={{
                            top: ((start - HOUR_START * 60) / 60) * HOUR_PX,
                            height: Math.max(((end - start) / 60) * HOUR_PX - 2, 18),
                            left: `calc(${(col / cols) * 100}% + 2px)`,
                            width: `calc(${100 / cols}% - 4px)`,
                          }}
                        >
                          <div className="flex items-center gap-1 font-semibold">{lisbonTime(m.starts_at)}{m.meeting_url && <Video className="h-3 w-3" />}</div>
                          <div className="truncate">{m.title}</div>
                          {m.contact_name && <div className="truncate opacity-80">{m.contact_name}</div>}
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
              <p className="px-3 py-2 text-xs text-muted">Horário visível: {HOUR_START}:00–{HOUR_END}:00. Reuniões fora deste horário aparecem na vista Agenda.</p>
            </div>
          </div>
        )}

        {view === "agenda" && (
          <div className="divide-y">
            {Array.from({ length: 31 }, (_, i) => addDaysISO(r.from, i)).filter((d) => byDay[d]).length === 0 && (
              <Empty title="Sem reuniões nem tarefas nos próximos 30 dias" />
            )}
            {Array.from({ length: 31 }, (_, i) => addDaysISO(r.from, i)).filter((d) => byDay[d]).map((d) => (
              <div key={d} className="flex flex-col gap-2 p-3 sm:flex-row">
                <div className={cn("w-44 shrink-0 text-sm font-medium", d === today && "text-brand")}>{cap(dayName.format(asDate(d)))}</div>
                <div className="flex-1 space-y-1.5">
                  {byDay[d].meetings.map((m) => (
                    <button key={m.id} onClick={() => setMeetingDlg({ open: true, meeting: m })} className="flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left text-sm hover:border-brand">
                      <span className="w-24 shrink-0 font-semibold">{lisbonTime(m.starts_at)}–{lisbonTime(m.ends_at)}</span>
                      <span className="min-w-0 flex-1 truncate">{m.title}{m.contact_name ? ` · ${m.contact_name}` : ""}</span>
                      <Badge className={MEETING_STATUS_CLASS[m.status]}>{MEETING_STATUS_LABELS[m.status]}</Badge>
                    </button>
                  ))}
                  {byDay[d].tasks.map((t) => (
                    <button key={t.id} onClick={() => setTaskDlg({ open: true, task: t })} className="flex w-full items-center gap-3 rounded-lg border border-dashed px-3 py-2 text-left text-sm hover:border-brand">
                      <span className="w-24 shrink-0 text-muted">{t.due_at ? lisbonTime(t.due_at) : ""}</span>
                      <CheckSquare className="h-4 w-4 shrink-0 text-muted" />
                      <span className={cn("min-w-0 flex-1 truncate", t.status === "concluida" && "line-through text-muted", t.overdue && "text-red-600")}>{t.title}</span>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
      <MeetingDialog open={meetingDlg.open} meeting={meetingDlg.meeting} defaultStart={meetingDlg.start} onOpenChange={(o) => setMeetingDlg((d) => ({ ...d, open: o }))} />
      <TaskDialog open={taskDlg.open} task={taskDlg.task} defaultDue={taskDlg.due} onOpenChange={(o) => setTaskDlg((d) => ({ ...d, open: o }))} />
    </div>
  );
}

export default function CalendarPage() {
  return (
    <RequireTenant>
      <CalendarInner />
    </RequireTenant>
  );
}
