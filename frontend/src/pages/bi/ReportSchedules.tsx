import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Download, FileText, Pencil, Play, Plus, Rocket, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api, apiDownload, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useSession } from "@/state/session";

interface Schedule {
  id: string; template_id: string; template_name: string | null; name: string; frequency: "daily" | "weekly" | "monthly";
  weekday: number; day_of_month: number; hour: number; format: "pdf" | "xlsx" | "csv"; recipient_ids: string[];
  recipient_names: string[]; channel_id: string | null; mode: "test" | "live"; enabled: boolean; description: string;
  next_run_at: string | null; last_run_at: string | null; last_status: string | null; is_demo: boolean;
}
interface Delivery { id: string; status: "sent" | "test" | "failed"; recipients: string[]; filename: string | null; size: number; error: string | null; manual: boolean; created_at: string }
interface ListOut { items: Schedule[]; users: { id: string; name: string }[]; channels: { id: string; name: string; mode: string; is_demo: boolean }[] }
interface Tpl { id: string; name: string }

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const WEEKDAYS = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"];
const D_STATUS: Record<Delivery["status"], { label: string; cls: string }> = {
  sent: { label: "Enviado", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" },
  test: { label: "Gerado (teste)", cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300" },
  failed: { label: "Falhou", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
};

export default function ReportSchedulesPage() {
  const { tenantId, isAdmin } = useSession();
  const qc = useQueryClient();
  const [edit, setEdit] = useState<Schedule | "new" | null>(null);
  const [live, setLive] = useState<Schedule | null>(null);
  const [hist, setHist] = useState<Schedule | null>(null);
  const list = useQuery({ queryKey: ["report-schedules", tenantId], queryFn: () => api<ListOut>("/reports/schedules") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["report-schedules"] });
  const run = useMutation({
    mutationFn: (id: string) => api<Delivery>(`/reports/schedules/${id}/run`, { method: "POST" }),
    onSuccess: (d) => {
      refresh();
      qc.invalidateQueries({ queryKey: ["report-deliveries"] });
      if (d.status === "failed") toast.error(d.error ?? "Falhou.");
      else toast.success(d.status === "sent" ? "Relatório enviado." : "Relatório gerado em modo de teste (não enviado).");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const mode = useMutation({
    mutationFn: ({ id, m }: { id: string; m: "test" | "live" }) => api(`/reports/schedules/${id}/mode`, { method: "POST", body: { mode: m } }),
    onSuccess: () => {
      refresh();
      setLive(null);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/reports/schedules/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return (
    <div className="space-y-4">
      <PageHeader
        title="Relatórios agendados"
        subtitle="Envio periódico de templates de relatório (PDF, Excel ou CSV) a utilizadores do CRM. Em modo de teste o ficheiro é gerado e guardado, sem envio."
        actions={<Button size="sm" onClick={() => setEdit("new")}><Plus className="h-4 w-4" /> Novo agendamento</Button>}
      />
      <RequireTenant>
        <Card className="overflow-hidden p-0">
          {list.isLoading ? (
            <div className="p-6"><Spinner /></div>
          ) : !list.data?.items.length ? (
            <Empty title="Sem relatórios agendados" icon={<CalendarClock className="h-8 w-8" />}>Crie primeiro um template em Relatórios e depois agende-o aqui.</Empty>
          ) : (
            <div className="divide-y">
              {list.data.items.map((s) => (
                <div key={s.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <FileText className="h-5 w-5 text-brand" />
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">{s.name} {s.is_demo && <span className="text-xs text-brand">· DEMONSTRAÇÃO</span>}</div>
                    <div className="text-xs text-muted">
                      {s.template_name} · {s.format.toUpperCase()} · {s.description} · Para: {s.recipient_names.join(", ")}
                    </div>
                    <div className="text-xs text-muted">
                      Próximo: {s.enabled && s.next_run_at ? fmtDateTime(s.next_run_at) : "—"}
                      {s.last_run_at && ` · Último: ${fmtDateTime(s.last_run_at)} (${D_STATUS[s.last_status as Delivery["status"]]?.label ?? s.last_status})`}
                    </div>
                  </div>
                  <Badge className={s.mode === "live" ? "bg-brand/15 text-brand" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}>
                    {s.mode === "live" ? "Envio autorizado" : "Modo de teste"}
                  </Badge>
                  {!s.enabled && <Badge>Pausado</Badge>}
                  <div className="flex gap-1">
                    <Button size="sm" variant="outline" onClick={() => run.mutate(s.id)} loading={run.isPending && run.variables === s.id}><Play className="h-4 w-4" /> Gerar agora</Button>
                    <Button size="sm" variant="ghost" onClick={() => setHist(s)}>Histórico</Button>
                    {isAdmin && (s.mode === "test" ? (
                      <Button size="sm" variant="ghost" onClick={() => setLive(s)}><Rocket className="h-4 w-4" /> Autorizar envio</Button>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => mode.mutate({ id: s.id, m: "test" })}>Voltar a teste</Button>
                    ))}
                    <Button size="icon" variant="ghost" onClick={() => setEdit(s)} title="Editar"><Pencil className="h-4 w-4" /></Button>
                    <Button size="icon" variant="ghost" title="Eliminar" onClick={() => window.confirm("Eliminar este agendamento e o histórico de ficheiros?") && del.mutate(s.id)}><Trash2 className="h-4 w-4 text-red-600" /></Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </RequireTenant>
      {edit && list.data && <EditDialog value={edit === "new" ? null : edit} data={list.data} onClose={() => setEdit(null)} onSaved={refresh} />}
      <Dialog
        open={!!live}
        onOpenChange={(o) => !o && setLive(null)}
        title="Autorizar envio por email"
        description="O relatório passa a ser enviado por email aos destinatários escolhidos."
        footer={
          <>
            <Button variant="ghost" onClick={() => setLive(null)}>Cancelar</Button>
            <Button onClick={() => live && mode.mutate({ id: live.id, m: "live" })} loading={mode.isPending}>Autorizo o envio</Button>
          </>
        }
      >
        <ul className="list-disc space-y-1 pl-5 text-sm">
          <li>Destinatários: {live?.recipient_names.join(", ")} (apenas utilizadores do CRM).</li>
          <li>O envio usa um canal de email da empresa em modo de produção; sem ele, o relatório continua a ser só gerado.</li>
          <li>A autorização fica registada na auditoria. Acrescentar destinatários volta a exigir autorização.</li>
        </ul>
      </Dialog>
      {hist && <History s={hist} onClose={() => setHist(null)} />}
    </div>
  );
}

function EditDialog({ value, data, onClose, onSaved }: { value: Schedule | null; data: ListOut; onClose: () => void; onSaved: () => void }) {
  const { tenantId } = useSession();
  const tpls = useQuery({ queryKey: ["report-templates", tenantId], queryFn: () => api<Tpl[]>("/reports/templates") });
  const [f, setF] = useState({
    template_id: value?.template_id ?? "", name: value?.name ?? "", frequency: value?.frequency ?? "weekly",
    weekday: value?.weekday ?? 0, day_of_month: value?.day_of_month ?? 1, hour: value?.hour ?? 8, format: value?.format ?? "pdf",
    recipient_ids: value?.recipient_ids ?? [], channel_id: value?.channel_id ?? "", enabled: value?.enabled ?? true,
  });
  const save = useMutation({
    mutationFn: () =>
      api(value ? `/reports/schedules/${value.id}` : "/reports/schedules", {
        method: value ? "PUT" : "POST",
        body: { ...f, channel_id: f.channel_id || null },
      }),
    onSuccess: () => {
      onSaved();
      onClose();
      toast.success("Agendamento guardado.");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((x) => ({ ...x, [k]: v }));
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={value ? "Editar agendamento" : "Novo relatório agendado"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancelar</Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!f.template_id || f.name.trim().length < 2 || !f.recipient_ids.length}>Guardar</Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Template de relatório" className="sm:col-span-2">
          <Select value={f.template_id} onChange={(e) => { set("template_id", e.target.value); if (!f.name) set("name", tpls.data?.find((t) => t.id === e.target.value)?.name ?? ""); }}>
            <option value="">—</option>
            {(tpls.data ?? []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </Select>
        </Field>
        <Field label="Nome" className="sm:col-span-2"><Input value={f.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="Frequência">
          <Select value={f.frequency} onChange={(e) => set("frequency", e.target.value as Schedule["frequency"])}>
            <option value="daily">Diária</option><option value="weekly">Semanal</option><option value="monthly">Mensal</option>
          </Select>
        </Field>
        {f.frequency === "weekly" && (
          <Field label="Dia da semana">
            <Select value={f.weekday} onChange={(e) => set("weekday", Number(e.target.value))}>
              {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </Select>
          </Field>
        )}
        {f.frequency === "monthly" && (
          <Field label="Dia do mês" hint="Em meses mais curtos usa o último dia."><Input type="number" min={1} max={31} value={f.day_of_month} onChange={(e) => set("day_of_month", Number(e.target.value))} /></Field>
        )}
        <Field label="Hora (Lisboa)"><Input type="number" min={0} max={23} value={f.hour} onChange={(e) => set("hour", Number(e.target.value))} /></Field>
        <Field label="Formato">
          <Select value={f.format} onChange={(e) => set("format", e.target.value as Schedule["format"])}>
            <option value="pdf">PDF</option><option value="xlsx">Excel</option><option value="csv">CSV</option>
          </Select>
        </Field>
        <Field label="Canal de email">
          <Select value={f.channel_id} onChange={(e) => set("channel_id", e.target.value)}>
            <option value="">Primeiro canal de email ativo</option>
            {data.channels.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.mode === "live" ? "produção" : "teste"})</option>)}
          </Select>
        </Field>
        <Field label="Destinatários (utilizadores do CRM)" className="sm:col-span-2">
          <div className="grid max-h-40 gap-1 overflow-y-auto rounded-lg border p-2 sm:grid-cols-2">
            {data.users.map((u) => (
              <label key={u.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={f.recipient_ids.includes(u.id)} onChange={(e) => set("recipient_ids", e.target.checked ? [...f.recipient_ids, u.id] : f.recipient_ids.filter((x) => x !== u.id))} />
                {u.name}
              </label>
            ))}
          </div>
        </Field>
        <label className="flex items-center gap-2 text-sm sm:col-span-2">
          <input type="checkbox" checked={f.enabled} onChange={(e) => set("enabled", e.target.checked)} /> Agendamento ativo
        </label>
      </div>
    </Dialog>
  );
}

function History({ s, onClose }: { s: Schedule; onClose: () => void }) {
  const q = useQuery({ queryKey: ["report-deliveries", s.id], queryFn: () => api<Delivery[]>(`/reports/schedules/${s.id}/deliveries`) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Histórico: ${s.name}`} wide>
      {q.isLoading ? (
        <Spinner />
      ) : !q.data?.length ? (
        <p className="text-sm text-muted">Ainda não foi gerado nenhum relatório.</p>
      ) : (
        <div className="divide-y rounded-lg border">
          {q.data.map((d) => (
            <div key={d.id} className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm">
              <Badge className={D_STATUS[d.status].cls}>{D_STATUS[d.status].label}</Badge>
              <span className="text-xs text-muted">{fmtDateTime(d.created_at)}{d.manual ? " · manual" : ""}</span>
              <span className="min-w-0 flex-1 truncate text-xs">{d.error ?? `Para: ${d.recipients.join(", ")}`}</span>
              {d.filename && (
                <Button size="sm" variant="ghost" onClick={() => apiDownload(`/reports/schedules/deliveries/${d.id}/download`)}>
                  <Download className="h-4 w-4" /> {d.filename.split(".").pop()?.toUpperCase()}
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
    </Dialog>
  );
}
