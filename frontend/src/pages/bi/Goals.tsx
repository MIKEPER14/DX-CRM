import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Target, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { ProgressBar, goalValue } from "@/components/dashboard/extraWidgets";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtPct, todayLisbon } from "@/lib/format";
import { useTenantUsers } from "@/lib/hooks";
import type { Goal, ReportCatalog } from "@/lib/types";
import { useSession } from "@/state/session";

const PERIOD_TYPES = { month: "Mês", quarter: "Trimestre", year: "Ano" } as const;

function GoalsInner() {
  const { tenantId, isAdmin } = useSession();
  const qc = useQueryClient();
  const today = todayLisbon();
  const [show, setShow] = useState<"current" | "all">("current");
  const { data: catalog } = useQuery({ queryKey: ["report-catalog"], queryFn: () => api<ReportCatalog>("/reports/catalog"), staleTime: Infinity });
  const { data: users } = useTenantUsers(isAdmin);
  const { data, isLoading } = useQuery({
    queryKey: ["goals", tenantId, show],
    queryFn: () => api<Goal[]>("/goals", { query: show === "current" ? { date_from: today, date_to: today } : {} }),
  });
  const [dlg, setDlg] = useState<{ open: boolean; goal: Goal | null }>({ open: false, goal: null });
  const [f, setF] = useState({ metric: "won_deals", period_type: "month", period_start: today, target: "", owner_id: "" });

  const save = useMutation({
    mutationFn: () =>
      dlg.goal
        ? api(`/goals/${dlg.goal.id}`, { method: "PATCH", body: { target: Number(f.target) } })
        : api("/goals", { method: "POST", body: { ...f, target: Number(f.target), owner_id: f.owner_id || null } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["goals"] });
      setDlg({ open: false, goal: null });
      toast.success("Objetivo guardado.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/goals/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["goals"] });
      toast.success("Objetivo eliminado.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });

  const open = (g: Goal | null) => {
    setF(g ? { metric: g.metric, period_type: g.period_type, period_start: g.period_start, target: String(g.target), owner_id: g.owner_id ?? "" } : { metric: "won_deals", period_type: "month", period_start: today, target: "", owner_id: "" });
    setDlg({ open: true, goal: g });
  };

  return (
    <div>
      <PageHeader
        title="Objetivos"
        subtitle="Metas da empresa ou de cada comercial. O realizado é calculado automaticamente a partir dos registos do CRM."
        actions={isAdmin && <Button onClick={() => open(null)}><Plus className="h-4 w-4" /> Novo objetivo</Button>}
      />
      <div className="mb-3 flex gap-2">
        <Select className="w-auto" value={show} onChange={(e) => setShow(e.target.value as "current" | "all")} aria-label="Mostrar">
          <option value="current">Em curso</option>
          <option value="all">Todos (incluindo anteriores)</option>
        </Select>
      </div>
      {isLoading ? <Spinner /> : !data?.length ? (
        <Card><Empty title="Sem objetivos" icon={<Target className="h-8 w-8" />}>{isAdmin ? "Defina objetivos mensais, trimestrais ou anuais para a empresa ou para cada comercial." : "Ainda não foram definidos objetivos."}</Empty></Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data.map((g) => (
            <Card key={g.id} className="p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs text-muted">{PERIOD_TYPES[g.period_type]} · {fmtDate(g.period_start)} – {fmtDate(g.period_end)}</div>
                  <h3 className="font-semibold">{g.metric_label}</h3>
                  <div className="text-sm text-muted">{g.owner_name ?? "Toda a empresa"}</div>
                </div>
                <div className="flex items-center gap-1">
                  {g.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
                  {isAdmin && (
                    <>
                      <Button size="icon" variant="ghost" className="h-8 w-8" onClick={() => open(g)} aria-label="Editar objetivo"><Pencil className="h-4 w-4" /></Button>
                      <Button size="icon" variant="ghost" className="h-8 w-8 text-red-600" onClick={() => remove.mutate(g.id)} aria-label="Eliminar objetivo"><Trash2 className="h-4 w-4" /></Button>
                    </>
                  )}
                </div>
              </div>
              <div className="mt-3 flex items-baseline justify-between">
                <span className="text-2xl font-semibold">{goalValue(g, g.actual)}</span>
                <span className="text-sm text-muted">de {goalValue(g, g.target)} · {fmtPct(g.progress_pct)}</span>
              </div>
              <div className="mt-2"><ProgressBar pct={g.progress_pct} /></div>
            </Card>
          ))}
        </div>
      )}
      <Dialog
        open={dlg.open}
        onOpenChange={(o) => setDlg((d) => ({ ...d, open: o }))}
        title={dlg.goal ? "Editar objetivo" : "Novo objetivo"}
        footer={<><Button variant="secondary" onClick={() => setDlg({ open: false, goal: null })}>Cancelar</Button><Button onClick={() => save.mutate()} loading={save.isPending} disabled={!(Number(f.target) > 0)}>Guardar</Button></>}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Métrica">
            <Select value={f.metric} disabled={!!dlg.goal} onChange={(e) => setF({ ...f, metric: e.target.value })}>
              {catalog?.goal_metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </Select>
          </Field>
          <Field label="Período">
            <Select value={f.period_type} disabled={!!dlg.goal} onChange={(e) => setF({ ...f, period_type: e.target.value })}>
              {Object.entries(PERIOD_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          </Field>
          <Field label="Data dentro do período" hint="Ajustada ao início do mês, trimestre ou ano."><Input type="date" disabled={!!dlg.goal} value={f.period_start} onChange={(e) => setF({ ...f, period_start: e.target.value })} /></Field>
          <Field label={f.metric === "revenue" ? "Meta (€)" : "Meta"}><Input type="number" min={0} step={f.metric === "revenue" ? 100 : 1} value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} /></Field>
          <Field label="Responsável" className="sm:col-span-2">
            <Select value={f.owner_id} disabled={!!dlg.goal} onChange={(e) => setF({ ...f, owner_id: e.target.value })}>
              <option value="">Toda a empresa</option>
              {users?.filter((u) => u.role === "sales" || u.role === "client_admin").map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </Select>
          </Field>
        </div>
      </Dialog>
    </div>
  );
}

export default function GoalsPage() {
  return (
    <RequireTenant>
      <GoalsInner />
    </RequireTenant>
  );
}
