import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ChevronDown, ChevronRight, Plus, Sparkles, Workflow as WorkflowIcon } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Tabs } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { CATEGORY_LABEL, RUN_STATUS, STEP_STATUS, type Catalog, type RunT, type WorkflowT } from "@/lib/workflows";
import { useSession } from "@/state/session";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");

type Tab = "workflows" | "execucoes" | "modelos";

export default function WorkflowsPage() {
  const [tab, setTab] = useState<Tab>("workflows");
  return (
    <div className="space-y-4">
      <PageHeader
        title="Workflows"
        subtitle="Automações comerciais com gatilhos, condições e ações. Todos começam desativados e em modo de teste (só simulam)."
      />
      <RequireTenant>
        <Tabs<Tab>
          tabs={[
            { key: "workflows", label: "Workflows" },
            { key: "execucoes", label: "Histórico de execuções" },
            { key: "modelos", label: "Modelos prontos" },
          ]}
          value={tab}
          onChange={setTab}
        />
        <div className="pt-2">
          {tab === "workflows" && <WorkflowTable />}
          {tab === "execucoes" && <AllRuns />}
          {tab === "modelos" && <Templates />}
        </div>
      </RequireTenant>
    </div>
  );
}

export function useCatalog() {
  const { tenantId } = useSession();
  return useQuery({ queryKey: ["wf-catalog", tenantId], queryFn: () => api<Catalog>("/workflows/catalog") });
}

export function WorkflowTable({ category, emptyHint }: { category?: string; emptyHint?: string }) {
  const { tenantId, isAdmin } = useSession();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const list = useQuery({
    queryKey: ["workflows", tenantId, category],
    queryFn: () => api<WorkflowT[]>("/workflows", { query: { category } }),
  });
  return (
    <Card className="overflow-hidden p-0">
      <div className="flex items-center justify-between border-b px-4 py-3">
        <span className="text-sm text-muted">{list.data?.length ?? 0} automações</span>
        {isAdmin && (
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus className="h-4 w-4" /> Novo workflow
          </Button>
        )}
      </div>
      {list.isLoading ? (
        <div className="p-6"><Spinner /></div>
      ) : !list.data?.length ? (
        <Empty title="Ainda não há automações" icon={<WorkflowIcon className="h-8 w-8" />}>
          {emptyHint ?? "Crie um workflow ou comece por um dos modelos prontos."}
        </Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-black/[0.03] text-left text-xs text-muted dark:bg-white/[0.03]">
              <tr>
                <th className="px-4 py-2">Nome</th>
                <th className="px-4 py-2">Gatilho</th>
                <th className="px-4 py-2">Estado</th>
                <th className="px-4 py-2 text-right">Execuções</th>
                <th className="px-4 py-2">Última</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {list.data.map((w) => (
                <tr key={w.id} className="cursor-pointer hover:bg-black/[0.02] dark:hover:bg-white/[0.03]" onClick={() => nav(`/workflows/${w.id}`)}>
                  <td className="px-4 py-2.5">
                    <div className="font-medium">{w.name}</div>
                    <div className="text-xs text-muted">
                      {CATEGORY_LABEL[w.category]} · {w.summary.nodes} blocos{w.is_demo ? " · DEMONSTRAÇÃO" : ""}
                    </div>
                  </td>
                  <td className="px-4 py-2.5">{w.trigger_label}</td>
                  <td className="px-4 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      <Badge className={w.enabled ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : ""}>{w.enabled ? "Ativo" : "Inativo"}</Badge>
                      <Badge className={w.mode === "live" ? "bg-brand/15 text-brand" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}>
                        {w.mode === "live" ? "Produção" : "Teste"}
                      </Badge>
                      {!!w.waiting && <Badge>{w.waiting} em espera</Badge>}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    {w.run_count}
                    {w.error_count > 0 && <span className="ml-1 text-xs text-red-600">({w.error_count} erros)</span>}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-muted">{w.last_run_at ? fmtDateTime(w.last_run_at) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <NewWorkflowDialog open={open} onOpenChange={setOpen} category={category} />
    </Card>
  );
}

function NewWorkflowDialog({ open, onOpenChange, category }: { open: boolean; onOpenChange: (o: boolean) => void; category?: string }) {
  const cat = useCatalog();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [trigger, setTrigger] = useState("lead.created");
  const create = useMutation({
    mutationFn: () =>
      api<WorkflowT>("/workflows", {
        method: "POST",
        body: {
          name,
          category: category ?? (trigger === "opportunity.no_response" ? "follow_up" : "workflow"),
          trigger_type: trigger,
          trigger_config: trigger === "opportunity.no_response" ? { hours: 48 } : {},
          graph: { nodes: [{ id: "t", type: "trigger", position: { x: 250, y: 40 }, data: {} }], edges: [] },
        },
      }),
    onSuccess: (w) => {
      qc.invalidateQueries({ queryKey: ["workflows"] });
      onOpenChange(false);
      nav(`/workflows/${w.id}`);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const groups = [...new Set((cat.data?.triggers ?? []).map((t) => t.group))];
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Novo workflow"
      description="Escolha o gatilho. Depois acrescente condições, ações e esperas no editor visual."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button onClick={() => create.mutate()} loading={create.isPending} disabled={name.trim().length < 2}>Criar e abrir editor</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Nome"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="ex.: Boas-vindas a novas leads" autoFocus /></Field>
        <Field label="Gatilho">
          <Select value={trigger} onChange={(e) => setTrigger(e.target.value)}>
            {groups.map((g) => (
              <optgroup key={g} label={g}>
                {cat.data?.triggers.filter((t) => t.group === g).map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
              </optgroup>
            ))}
          </Select>
        </Field>
      </div>
    </Dialog>
  );
}

export function Templates({ only, stageId, compact }: { only?: string[]; stageId?: string; compact?: boolean }) {
  const cat = useCatalog();
  const { isAdmin } = useSession();
  const nav = useNavigate();
  const qc = useQueryClient();
  const use = useMutation({
    mutationFn: (key: string) => api<WorkflowT>("/workflows/from-template", { method: "POST", body: { template: key, stage_id: stageId } }),
    onSuccess: (w) => {
      qc.invalidateQueries({ queryKey: ["workflows"] });
      toast.success("Workflow criado (desativado e em modo de teste).");
      if (!compact) nav(`/workflows/${w.id}`);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  if (cat.isLoading) return <Spinner />;
  const items = (cat.data?.templates ?? []).filter((t) => (only ? only.includes(t.key) : true) && (stageId ? true : !t.needs_stage));
  return (
    <div className={cn("grid gap-3", compact ? "" : "md:grid-cols-2 xl:grid-cols-3")}>
      {items.map((t) => (
        <Card key={t.key} className="flex flex-col p-4">
          <div className="flex items-center gap-2 font-semibold"><Sparkles className="h-4 w-4 text-brand" /> {t.name}</div>
          <p className="mt-1 flex-1 text-sm text-muted">{t.description}</p>
          <div className="mt-3 flex items-center justify-between">
            <Badge>{cat.data?.triggers.find((x) => x.key === t.trigger_type)?.label}</Badge>
            {isAdmin && <Button size="sm" variant="outline" onClick={() => use.mutate(t.key)} loading={use.isPending && use.variables === t.key}>Usar modelo</Button>}
          </div>
        </Card>
      ))}
      {!items.length && <p className="text-sm text-muted">Sem modelos para mostrar.</p>}
    </div>
  );
}

function AllRuns() {
  const { tenantId } = useSession();
  const [status, setStatus] = useState("");
  const runs = useQuery({
    queryKey: ["wf-runs-all", tenantId, status],
    queryFn: () => api<RunT[]>("/workflows/runs", { query: { status, limit: 100 } }),
    refetchInterval: 15000,
  });
  return (
    <Card className="p-4">
      <div className="mb-3 flex items-center gap-2">
        <Select className="w-56" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
          <option value="">Todos os estados</option>
          {Object.entries(RUN_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
      </div>
      <RunList runs={runs.data ?? []} loading={runs.isLoading} showWorkflow />
    </Card>
  );
}

export function RunList({ runs, loading, highlight, showWorkflow, onOpen }: {
  runs: RunT[];
  loading: boolean;
  highlight?: string | null;
  showWorkflow?: boolean;
  onOpen?: (r: RunT) => void;
}) {
  const qc = useQueryClient();
  const { isAdmin } = useSession();
  const [open, setOpen] = useState<string | null>(highlight ?? null);
  const cancel = useMutation({
    mutationFn: (id: string) => api(`/workflows/runs/${id}/cancel`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wf-runs"] });
      qc.invalidateQueries({ queryKey: ["wf-runs-all"] });
      toast.success("Execução cancelada.");
    },
  });
  if (loading) return <Spinner />;
  if (!runs.length) return <p className="text-sm text-muted">Sem execuções. Use «Testar agora» ou ative o workflow.</p>;
  return (
    <div className="divide-y rounded-lg border" data-testid="run-list">
      {runs.map((r) => {
        const s = RUN_STATUS[r.status];
        const isOpen = open === r.id;
        return (
          <div key={r.id} className={cn(highlight === r.id && "bg-brand/5")}>
            <button
              className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm hover:bg-black/[0.02] dark:hover:bg-white/[0.03]"
              onClick={() => {
                setOpen(isOpen ? null : r.id);
                onOpen?.(r);
              }}
            >
              {isOpen ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronRight className="h-4 w-4 shrink-0" />}
              <Badge className={s.cls}>{s.label}</Badge>
              <Badge className={r.mode === "live" ? "" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}>
                {r.manual ? "Teste manual" : r.mode === "live" ? "Produção" : "Simulação"}
              </Badge>
              <span className="min-w-0 flex-1 truncate">
                {showWorkflow && r.workflow_name ? <Link to={`/workflows/${r.workflow_id}`} className="font-medium hover:underline" onClick={(e) => e.stopPropagation()}>{r.workflow_name}</Link> : r.trigger_label}
                {r.error && <span className="ml-2 text-xs text-red-600"><AlertTriangle className="inline h-3 w-3" /> {r.error}</span>}
              </span>
              {r.contact_id && (
                <Link to={`/contactos?ficha=${r.contact_id}`} className="text-xs text-brand hover:underline" onClick={(e) => e.stopPropagation()}>Ficha</Link>
              )}
              <span className="shrink-0 text-xs text-muted">{r.started_at ? fmtDateTime(r.started_at) : ""}</span>
            </button>
            {isOpen && (
              <div className="space-y-1 px-10 pb-3">
                {r.steps.map((st, i) => (
                  <div key={i} className="flex gap-2 text-xs">
                    <span
                      className={cn(
                        "mt-0.5 h-2 w-2 shrink-0 rounded-full",
                        st.status === "ok" ? "bg-emerald-500" : st.status === "simulated" ? "bg-amber-500" : st.status === "waiting" ? "bg-sky-500" : st.status === "error" || st.status === "blocked" ? "bg-red-500" : "bg-zinc-400",
                      )}
                    />
                    <span className="w-44 shrink-0 font-medium">{st.label || "—"}</span>
                    <span className="w-20 shrink-0 text-muted">{STEP_STATUS[st.status] ?? st.status}</span>
                    <span className="flex-1">{st.detail}</span>
                  </div>
                ))}
                {r.status === "waiting" && (
                  <div className="pt-1 text-xs">
                    Retoma a {r.resume_at ? fmtDateTime(r.resume_at) : "—"}.{" "}
                    {isAdmin && <button className="text-red-600 hover:underline" onClick={() => cancel.mutate(r.id)}>Cancelar execução</button>}
                  </div>
                )}
                {r.depth > 0 && <div className="pt-1 text-[11px] text-muted">Execução encadeada (nível {r.depth}) — originada por outra automação.</div>}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
