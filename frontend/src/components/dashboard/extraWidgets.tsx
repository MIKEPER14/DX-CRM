import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { AlertTriangle, CalendarClock, Target } from "lucide-react";
import { Card, Empty, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { addDaysISO, lisbonTime } from "@/lib/datetime";
import { fmtDate, fmtDateTime, fmtEUR, fmtNum, todayLisbon } from "@/lib/format";
import type { Goal, Meeting, TaskList } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

function Frame({ title, link, children }: { title: string; link?: { to: string; label: string }; children: React.ReactNode }) {
  return (
    <Card className="flex h-full flex-col p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {link && <Link to={link.to} className="text-xs text-brand hover:underline">{link.label}</Link>}
      </div>
      <div className="min-h-0 flex-1">{children}</div>
    </Card>
  );
}

export function ProgressBar({ pct }: { pct: number | null }) {
  const v = Math.max(0, Math.min(100, pct ?? 0));
  return (
    <div className="h-2 overflow-hidden rounded-full bg-black/5 dark:bg-white/10" role="progressbar" aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn("h-full rounded-full", v >= 100 ? "bg-green-600" : "bg-brand")} style={{ width: `${v}%` }} />
    </div>
  );
}

export const goalValue = (g: Goal, v: number) => (g.metric === "revenue" ? fmtEUR(v) : fmtNum(Math.round(v)));

export function GoalsWidget() {
  const { tenantId: activeTenant, hasModule } = useSession();
  const contracted = hasModule("relatorios");
  const tenantId = contracted ? activeTenant : null;
  const today = todayLisbon();
  const { data, isLoading } = useQuery({
    queryKey: ["goals", tenantId, "widget", today],
    queryFn: () => api<Goal[]>("/goals", { query: { date_from: today, date_to: today } }),
    enabled: !!tenantId,
  });
  return (
    <Frame title="Objetivos em curso" link={{ to: "/objetivos", label: "Ver objetivos" }}>
      {!contracted ? (
        <Empty title="Módulo «Relatórios e BI» não incluído no plano" />
      ) : !tenantId ? (
        <Empty title="Selecione uma empresa" />
      ) : isLoading ? (
        <Spinner />
      ) : !data?.length ? (
        <Empty title="Sem objetivos para o período atual" icon={<Target className="h-8 w-8" />} />
      ) : (
        <ul className="space-y-3">
          {data.slice(0, 6).map((g) => (
            <li key={g.id}>
              <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
                <span className="truncate">{g.metric_label}{g.owner_name ? ` · ${g.owner_name}` : ""}</span>
                <span className="shrink-0 text-xs text-muted">{goalValue(g, g.actual)} / {goalValue(g, g.target)}</span>
              </div>
              <ProgressBar pct={g.progress_pct} />
            </li>
          ))}
        </ul>
      )}
    </Frame>
  );
}

export function AgendaWidget() {
  const { tenantId: activeTenant, hasModule } = useSession();
  const contracted = hasModule("tarefas");
  const tenantId = contracted ? activeTenant : null;
  const today = todayLisbon();
  const { data: meetings, isLoading } = useQuery({
    queryKey: ["agenda-widget", tenantId, "meetings", today],
    queryFn: () => api<Meeting[]>("/meetings", { query: { date_from: today, date_to: addDaysISO(today, 7), status: "agendada", scope: "mine" } }),
    enabled: !!tenantId,
  });
  const { data: overdue } = useQuery({
    queryKey: ["agenda-widget", tenantId, "overdue"],
    queryFn: () => api<TaskList>("/tasks", { query: { due: "overdue", scope: "mine", page_size: 5 } }),
    enabled: !!tenantId,
  });
  return (
    <Frame title="A minha agenda (7 dias)" link={{ to: "/calendario", label: "Abrir calendário" }}>
      {!contracted ? (
        <Empty title="Módulo «Tarefas e calendário» não incluído no plano" />
      ) : !tenantId ? (
        <Empty title="Selecione uma empresa" />
      ) : isLoading ? (
        <Spinner />
      ) : (
        <div className="space-y-3 text-sm">
          {!!overdue?.counts.overdue && (
            <Link to="/tarefas?vista=overdue" className="flex items-center gap-2 rounded-lg bg-red-50 px-3 py-2 text-red-700 dark:bg-red-500/10 dark:text-red-300">
              <AlertTriangle className="h-4 w-4" /> {overdue.counts.overdue} tarefa(s) em atraso
            </Link>
          )}
          {!meetings?.length ? (
            <Empty title="Sem reuniões agendadas" icon={<CalendarClock className="h-8 w-8" />} />
          ) : (
            <ul className="divide-y">
              {meetings.slice(0, 6).map((m) => (
                <li key={m.id} className="flex items-center gap-2 py-1.5">
                  <span className="w-24 shrink-0 text-xs text-muted">{fmtDate(m.starts_at).slice(0, 5)} {lisbonTime(m.starts_at)}</span>
                  <span className="min-w-0 flex-1 truncate" title={`${m.title} · ${fmtDateTime(m.starts_at)}`}>{m.title}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Frame>
  );
}
