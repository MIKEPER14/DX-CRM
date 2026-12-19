import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { CheckSquare, Plus } from "lucide-react";
import { Pagination } from "@/components/Pagination";
import { RequireTenant } from "@/components/RequireTenant";
import { TaskDialog } from "@/components/agenda/AgendaDialogs";
import { TaskList } from "@/components/agenda/TaskList";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { Button, Card, Empty, Input, PageHeader, Select, Spinner, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { useTenantUsers } from "@/lib/hooks";
import type { Task, TaskList as TaskListT } from "@/lib/types";
import { useSession } from "@/state/session";

type View = "open" | "today" | "overdue" | "week" | "done";

const VIEW_QUERY: Record<View, Record<string, string>> = {
  open: { status: "pendente" },
  today: { status: "pendente", due: "today" },
  overdue: { due: "overdue" },
  week: { status: "pendente", due: "week" },
  done: { status: "concluida" },
};

function TasksInner() {
  const { tenantId, canWrite, isAdmin } = useSession();
  const [params, setParams] = useSearchParams();
  const view = (params.get("vista") as View) || (params.get("due") === "overdue" ? "overdue" : "open");
  const [scope, setScope] = useState<"all" | "mine">("all");
  const [owner, setOwner] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [dialog, setDialog] = useState<{ open: boolean; task: Task | null }>({ open: false, task: null });
  const [contact, setContact] = useState<string | null>(null);
  const { data: users } = useTenantUsers(isAdmin);

  const { data, isLoading } = useQuery({
    queryKey: ["tasks", tenantId, view, scope, owner, search, page],
    queryFn: () => api<TaskListT>("/tasks", { query: { ...VIEW_QUERY[view], scope, owner_id: owner, search, page, page_size: 50 } }),
    placeholderData: (p) => p,
  });
  const setView = (v: View) => {
    setPage(1);
    setParams({ vista: v });
  };
  const counts = data?.counts;

  return (
    <div>
      <PageHeader
        title="Tarefas"
        subtitle="Tarefas, chamadas e lembretes da equipa, com prioridades, recorrência e monitorização de atrasos."
        actions={canWrite && <Button onClick={() => setDialog({ open: true, task: null })}><Plus className="h-4 w-4" /> Nova tarefa</Button>}
      />
      <div className="mb-3 grid grid-cols-3 gap-2 sm:max-w-md">
        <button onClick={() => setView("overdue")} className="rounded-xl border surface p-3 text-left hover:border-brand">
          <div className="text-xs text-muted">Em atraso</div>
          <div className={counts?.overdue ? "text-xl font-semibold text-red-600" : "text-xl font-semibold"}>{counts?.overdue ?? "—"}</div>
        </button>
        <button onClick={() => setView("today")} className="rounded-xl border surface p-3 text-left hover:border-brand">
          <div className="text-xs text-muted">Para hoje</div>
          <div className="text-xl font-semibold">{counts?.today ?? "—"}</div>
        </button>
        <button onClick={() => setView("open")} className="rounded-xl border surface p-3 text-left hover:border-brand">
          <div className="text-xs text-muted">Pendentes</div>
          <div className="text-xl font-semibold">{counts?.open ?? "—"}</div>
        </button>
      </div>
      <Card className="p-0">
        <div className="px-3 pt-2">
          <Tabs<View>
            value={view}
            onChange={setView}
            tabs={[
              { key: "open", label: "Pendentes" },
              { key: "today", label: "Hoje" },
              { key: "overdue", label: "Em atraso" },
              { key: "week", label: "Próximos 7 dias" },
              { key: "done", label: "Concluídas" },
            ]}
          />
        </div>
        <div className="flex flex-wrap gap-2 p-3">
          <Input className="max-w-xs" placeholder="Pesquisar tarefas…" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          <Select className="w-auto" value={scope} onChange={(e) => { setScope(e.target.value as "all" | "mine"); setPage(1); }} aria-label="Âmbito">
            <option value="all">Todas as que posso ver</option>
            <option value="mine">Atribuídas a mim</option>
          </Select>
          {isAdmin && (
            <Select className="w-auto" value={owner} onChange={(e) => { setOwner(e.target.value); setPage(1); }} aria-label="Responsável">
              <option value="">Todos os responsáveis</option>
              {users?.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </Select>
          )}
        </div>
        <div className="px-3 pb-3">
          {isLoading ? (
            <Spinner />
          ) : !data?.items.length ? (
            <Empty title="Sem tarefas nesta vista" icon={<CheckSquare className="h-8 w-8" />}>
              {canWrite ? "Crie uma tarefa aqui ou a partir da ficha de um contacto." : "Não existem tarefas para mostrar."}
            </Empty>
          ) : (
            <TaskList tasks={data.items} onOpen={(t) => setDialog({ open: true, task: t })} onOpenContact={setContact} />
          )}
        </div>
        {data && data.total > data.page_size && <Pagination page={page} pageSize={data.page_size} total={data.total} onPage={setPage} />}
      </Card>
      <TaskDialog open={dialog.open} task={dialog.task} onOpenChange={(o) => setDialog((d) => ({ ...d, open: o }))} />
      <ContactDrawer contactId={contact} onClose={() => setContact(null)} />
    </div>
  );
}

export default function TasksPage() {
  return (
    <RequireTenant>
      <TasksInner />
    </RequireTenant>
  );
}
