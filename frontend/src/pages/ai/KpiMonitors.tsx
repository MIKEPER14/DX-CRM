import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { fmtValue } from "@/components/ai/ToolResult";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useSession } from "@/state/session";

interface Monitor {
  id: string; name: string; metric: string; metric_label: string; format: string; period: string; period_label: string;
  comparator: "lt" | "gt"; threshold: number; notify: boolean; enabled: boolean; value: number | null; previous: number | null;
  status: "ok" | "alert" | "no_data" | null; last_checked_at: string | null; last_alert_at: string | null; is_demo: boolean;
}
interface Meta { metrics: { key: string; label: string; format: string }[]; periods: { key: string; label: string }[] }
type Form = Pick<Monitor, "name" | "metric" | "period" | "comparator" | "threshold" | "notify" | "enabled">;

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const STATUS = {
  ok: { label: "Dentro do limite", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" },
  alert: { label: "Em alerta", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
  no_data: { label: "Sem dados", cls: "" },
};
const EMPTY: Form = { name: "", metric: "new_leads", period: "30d", comparator: "lt", threshold: 0, notify: true, enabled: true };

export default function KpiMonitorsPage() {
  const { tenantId, isAdmin } = useSession();
  const qc = useQueryClient();
  const [edit, setEdit] = useState<(Form & { id?: string }) | null>(null);
  const meta = useQuery({ queryKey: ["kpi-meta"], queryFn: () => api<Meta>("/kpi-monitors/metrics"), staleTime: 600000 });
  const list = useQuery({ queryKey: ["kpi-monitors", tenantId], queryFn: () => api<Monitor[]>("/kpi-monitors") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["kpi-monitors"] });
  const save = useMutation({
    mutationFn: (f: Form & { id?: string }) => {
      const { id, ...body } = f;
      return id ? api(`/kpi-monitors/${id}`, { method: "PUT", body }) : api("/kpi-monitors", { method: "POST", body });
    },
    onSuccess: () => {
      toast.success("Monitor guardado.");
      setEdit(null);
      refresh();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/kpi-monitors/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <div className="space-y-4">
      <PageHeader
        title="Monitorização de KPI"
        subtitle="Defina limites para os indicadores mais importantes. Quando um indicador passa o limite, os administradores recebem uma notificação (uma vez por alteração de estado)."
        actions={isAdmin && <Button onClick={() => setEdit({ ...EMPTY })}><Plus className="h-4 w-4" /> Novo monitor</Button>}
      />
      <RequireTenant>
        {list.isLoading ? (
          <Spinner />
        ) : (list.data ?? []).length === 0 ? (
          <Card><Empty title="Sem monitores de KPI" icon={<Activity className="h-8 w-8" />} /></Card>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {list.data!.map((m) => {
              const st = m.enabled && m.status ? STATUS[m.status] : null;
              return (
                <Card key={m.id} className={`space-y-2 p-4 ${m.status === "alert" && m.enabled ? "border-red-500/50" : ""}`}>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-medium">{m.name}</p>
                      <p className="text-xs text-muted">{m.metric_label} · {m.period_label}</p>
                    </div>
                    {isAdmin && (
                      <div className="flex">
                        <Button size="icon" variant="ghost" aria-label="Editar" onClick={() => setEdit({ ...m })}><Pencil className="h-4 w-4" /></Button>
                        <Button
                          size="icon" variant="ghost" aria-label="Eliminar"
                          onClick={() => window.confirm(`Eliminar o monitor «${m.name}»?`) && del.mutate(m.id)}
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    )}
                  </div>
                  <p className="text-2xl font-semibold tabular-nums">{m.enabled ? fmtValue(m.value, m.format) : "—"}</p>
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    {st ? <Badge className={st.cls}>{st.label}</Badge> : <Badge>Desativado</Badge>}
                    <span className="text-muted">
                      Alerta se {m.comparator === "lt" ? "abaixo de" : "acima de"} {fmtValue(m.threshold, m.format)}
                    </span>
                    {m.is_demo && <Badge>DEMONSTRAÇÃO</Badge>}
                  </div>
                  {m.previous !== null && m.enabled && (
                    <p className="text-xs text-muted">Período anterior: {fmtValue(m.previous, m.format)}</p>
                  )}
                  {m.last_alert_at && <p className="text-xs text-muted">Último alerta: {fmtDateTime(m.last_alert_at)}</p>}
                </Card>
              );
            })}
          </div>
        )}
        <MonitorDialog value={edit} meta={meta.data} onClose={() => setEdit(null)} onSave={(f) => save.mutate(f)} saving={save.isPending} />
      </RequireTenant>
    </div>
  );
}

function MonitorDialog({
  value, meta, onClose, onSave, saving,
}: { value: (Form & { id?: string }) | null; meta?: Meta; onClose: () => void; onSave: (f: Form & { id?: string }) => void; saving: boolean }) {
  const [f, setF] = useState<(Form & { id?: string }) | null>(value);
  const [prev, setPrev] = useState(value);
  if (value !== prev) {
    setPrev(value);
    setF(value);
  }
  if (!f) return null;
  return (
    <Dialog
      open={!!value}
      onOpenChange={(o) => !o && onClose()}
      title={f.id ? "Editar monitor" : "Novo monitor de KPI"}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancelar</Button>
          <Button loading={saving} disabled={f.name.trim().length < 2} onClick={() => onSave(f)}>Guardar</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Nome"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: CPL acima do aceitável" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Indicador">
            <Select value={f.metric} onChange={(e) => setF({ ...f, metric: e.target.value })}>
              {meta?.metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </Select>
          </Field>
          <Field label="Período">
            <Select value={f.period} onChange={(e) => setF({ ...f, period: e.target.value })}>
              {meta?.periods.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
            </Select>
          </Field>
          <Field label="Alerta quando">
            <Select value={f.comparator} onChange={(e) => setF({ ...f, comparator: e.target.value as Form["comparator"] })}>
              <option value="lt">Abaixo do limite</option>
              <option value="gt">Acima do limite</option>
            </Select>
          </Field>
          <Field label="Limite">
            <Input type="number" step="any" value={f.threshold} onChange={(e) => setF({ ...f, threshold: Number(e.target.value) })} />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.notify} onChange={(e) => setF({ ...f, notify: e.target.checked })} /> Notificar os administradores
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} /> Ativo
        </label>
      </div>
    </Dialog>
  );
}
