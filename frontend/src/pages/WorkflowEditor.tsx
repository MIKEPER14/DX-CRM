import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  addEdge,
  Background,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ArrowLeft,
  Clock,
  Copy,
  FlaskConical,
  GitBranch,
  Play,
  Plus,
  Power,
  Rocket,
  Save,
  Trash2,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

import { cn } from "@/lib/utils";
import {
  CATEGORY_LABEL,
  newId,
  nodeSummary,
  type Catalog,
  type Graph,
  type NodeData,
  type NodeKind,
  type Rule,
  type RunT,
  type WorkflowT,
} from "@/lib/workflows";
import { useSession } from "@/state/session";
import { RunList } from "./Workflows";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const CatalogCtx = createContext<Catalog | null>(null);

type FlowNode = Node<NodeData, NodeKind>;

// ---------------------------------------------------------------- Blocos do canvas

const shell = "min-w-[220px] max-w-[260px] rounded-xl border-2 bg-[var(--surface)] px-3 py-2 text-xs shadow-sm";

function TriggerNode({ selected }: NodeProps<FlowNode>) {
  const label = useContext(TriggerLabelCtx);
  return (
    <div className={cn(shell, "border-brand", selected && "ring-2 ring-brand/40")}>
      <div className="flex items-center gap-1.5 font-semibold text-brand"><Zap className="h-3.5 w-3.5" /> Gatilho</div>
      <div className="mt-0.5 text-sm font-medium">{label}</div>
      <Handle type="source" position={Position.Bottom} className="!h-3 !w-3 !bg-brand" />
    </div>
  );
}

function ConditionNode({ data, selected }: NodeProps<FlowNode>) {
  const cat = useContext(CatalogCtx);
  return (
    <div className={cn(shell, "border-sky-500", selected && "ring-2 ring-sky-400/40")}>
      <Handle type="target" position={Position.Top} className="!h-3 !w-3 !bg-sky-500" />
      <div className="flex items-center gap-1.5 font-semibold text-sky-600 dark:text-sky-400">
        <GitBranch className="h-3.5 w-3.5" /> {data.label || "Condição (Se / Senão)"}
      </div>
      <div className="mt-0.5 line-clamp-3 text-[11px] text-muted">{nodeSummary({ type: "condition", data }, cat)}</div>
      <div className="mt-2 flex justify-between text-[10px] font-semibold">
        <span className="text-emerald-600">Sim</span>
        <span className="text-red-600">Não</span>
      </div>
      <Handle id="yes" type="source" position={Position.Bottom} style={{ left: "22%" }} className="!h-3 !w-3 !bg-emerald-500" />
      <Handle id="no" type="source" position={Position.Bottom} style={{ left: "78%" }} className="!h-3 !w-3 !bg-red-500" />
    </div>
  );
}

function ActionNode({ data, selected }: NodeProps<FlowNode>) {
  const cat = useContext(CatalogCtx);
  const spec = cat?.actions.find((a) => a.key === data.action);
  return (
    <div className={cn(shell, "border-violet-500", selected && "ring-2 ring-violet-400/40")}>
      <Handle type="target" position={Position.Top} className="!h-3 !w-3 !bg-violet-500" />
      <div className="flex items-center gap-1.5 font-semibold text-violet-600 dark:text-violet-400">
        <Play className="h-3.5 w-3.5" /> {data.label || spec?.label || "Ação"}
      </div>
      <div className="mt-0.5 line-clamp-2 text-[11px] text-muted">{nodeSummary({ type: "action", data }, cat)}</div>
      {spec?.external && <div className="mt-1 text-[10px] font-semibold text-amber-600">Envio externo · só em produção</div>}
      <Handle type="source" position={Position.Bottom} className="!h-3 !w-3 !bg-violet-500" />
    </div>
  );
}

function WaitNode({ data, selected }: NodeProps<FlowNode>) {
  return (
    <div className={cn(shell, "border-amber-500", selected && "ring-2 ring-amber-400/40")}>
      <Handle type="target" position={Position.Top} className="!h-3 !w-3 !bg-amber-500" />
      <div className="flex items-center gap-1.5 font-semibold text-amber-600"><Clock className="h-3.5 w-3.5" /> {data.label || "Aguardar"}</div>
      <div className="mt-0.5 text-[11px] text-muted">{nodeSummary({ type: "wait", data })}</div>
      <Handle type="source" position={Position.Bottom} className="!h-3 !w-3 !bg-amber-500" />
    </div>
  );
}

const TriggerLabelCtx = createContext<string>("");
const nodeTypes = { trigger: TriggerNode, condition: ConditionNode, action: ActionNode, wait: WaitNode };

function edgeStyle(e: Edge): Edge {
  const color = e.sourceHandle === "yes" ? "#10b981" : e.sourceHandle === "no" ? "#ef4444" : "#94a3b8";
  return {
    ...e,
    label: e.sourceHandle === "yes" ? "Sim" : e.sourceHandle === "no" ? "Não" : undefined,
    style: { stroke: color, strokeWidth: 2 },
    markerEnd: { type: MarkerType.ArrowClosed, color },
  };
}

const toFlow = (g: Graph) => ({
  nodes: g.nodes.map((n) => ({ id: n.id, type: n.type, position: n.position, data: n.data, deletable: n.type !== "trigger" })) as FlowNode[],
  edges: g.edges.map((e) => edgeStyle({ id: e.id, source: e.source, target: e.target, sourceHandle: e.sourceHandle ?? undefined })),
});

const fromFlow = (nodes: FlowNode[], edges: Edge[]): Graph => ({
  nodes: nodes.map((n) => ({ id: n.id, type: n.type as NodeKind, position: n.position, data: n.data })),
  edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, ...(e.sourceHandle ? { sourceHandle: e.sourceHandle } : {}) })),
});

// ---------------------------------------------------------------- Página

export default function WorkflowEditorPage() {
  const { id } = useParams();
  const { tenantId } = useSession();
  const wf = useQuery({ queryKey: ["workflow", id], queryFn: () => api<WorkflowT>(`/workflows/${id}`), enabled: !!id });
  const cat = useQuery({ queryKey: ["wf-catalog", tenantId], queryFn: () => api<Catalog>("/workflows/catalog") });
  return (
    <RequireTenant>
      {wf.isLoading || cat.isLoading ? (
        <div className="flex justify-center py-20"><Spinner /></div>
      ) : wf.data && cat.data ? (
        <CatalogCtx.Provider value={cat.data}>
          <Editor key={wf.data.id + wf.data.updated_at} wf={wf.data} cat={cat.data} />
        </CatalogCtx.Provider>
      ) : (
        <Card className="p-8 text-center text-sm text-muted">Workflow não encontrado.</Card>
      )}
    </RequireTenant>
  );
}

function Editor({ wf, cat }: { wf: WorkflowT; cat: Catalog }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { isAdmin } = useSession();
  const [params, setParams] = useSearchParams();
  const initial = useMemo(() => toFlow(wf.graph), [wf.graph]);
  const [nodes, setNodes, onNodesChange] = useNodesState<FlowNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const [name, setName] = useState(wf.name);
  const [description, setDescription] = useState(wf.description ?? "");
  const [category, setCategory] = useState(wf.category);
  const [trigger, setTrigger] = useState(wf.trigger_type);
  const [config, setConfig] = useState<Record<string, unknown>>(wf.trigger_config ?? {});
  const [selected, setSelected] = useState<string | null>(nodes.find((n) => n.type === "trigger")?.id ?? null);
  const [dirty, setDirty] = useState(false);
  const [testOpen, setTestOpen] = useState(false);
  const [liveOpen, setLiveOpen] = useState(false);
  const triggerLabel = cat.triggers.find((t) => t.key === trigger)?.label ?? trigger;
  const runs = useQuery({
    queryKey: ["wf-runs", wf.id],
    queryFn: () => api<RunT[]>("/workflows/runs", { query: { workflow_id: wf.id, limit: 30 } }),
    refetchInterval: 15000,
  });
  const highlight = params.get("execucao");

  useEffect(() => setDirty(true), [name, description, category, trigger, config]);
  useEffect(() => setDirty(false), []);

  const onConnect = useCallback(
    (c: Connection) => {
      setEdges((eds) => {
        const clean = eds.filter((e) => !(e.source === c.source && (e.sourceHandle ?? null) === (c.sourceHandle ?? null)));
        return addEdge(edgeStyle({ ...c, id: `e-${c.source}-${c.sourceHandle ?? "out"}-${c.target}` } as Edge), clean);
      });
      setDirty(true);
    },
    [setEdges],
  );

  const add = (type: NodeKind, data: NodeData) => {
    const sel = nodes.find((n) => n.id === selected) ?? nodes[nodes.length - 1];
    const id = newId(type[0]);
    const position = { x: (sel?.position.x ?? 250) + 20, y: (sel?.position.y ?? 0) + 150 };
    setNodes((ns) => [...ns.map((n) => ({ ...n, selected: false })), { id, type, position, data, selected: true }]);
    if (sel && type !== "trigger" && !edges.some((e) => e.source === sel.id && sel.type !== "condition")) {
      const handle = sel.type === "condition" ? (edges.some((e) => e.source === sel.id && e.sourceHandle === "yes") ? "no" : "yes") : undefined;
      if (!(sel.type === "condition" && edges.some((e) => e.source === sel.id && e.sourceHandle === handle))) {
        setEdges((eds) => addEdge(edgeStyle({ id: `e-${sel.id}-${handle ?? "out"}-${id}`, source: sel.id, target: id, sourceHandle: handle } as Edge), eds));
      }
    }
    setSelected(id);
    setDirty(true);
  };

  const updateData = (id: string, patch: Partial<NodeData>) => {
    setNodes((ns) => ns.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...patch } } : n)));
    setDirty(true);
  };
  const remove = (id: string) => {
    setNodes((ns) => ns.filter((n) => n.id !== id));
    setEdges((es) => es.filter((e) => e.source !== id && e.target !== id));
    setSelected(null);
    setDirty(true);
  };

  const save = useMutation({
    mutationFn: () =>
      api<WorkflowT>(`/workflows/${wf.id}`, {
        method: "PUT",
        body: { name, description: description || null, category, trigger_type: trigger, trigger_config: config, graph: fromFlow(nodes, edges) },
      }),
    onSuccess: (w) => {
      toast.success(w.mode !== wf.mode ? "Guardado. Voltou ao modo de teste: confirme de novo o modo de produção." : "Workflow guardado.");
      setDirty(false);
      qc.setQueryData(["workflow", wf.id], w);
      qc.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const state = useMutation({
    mutationFn: (body: { enabled?: boolean; mode?: "test" | "live" }) => api<WorkflowT>(`/workflows/${wf.id}/state`, { method: "POST", body }),
    onSuccess: (w) => {
      qc.setQueryData(["workflow", wf.id], w);
      qc.invalidateQueries({ queryKey: ["workflows"] });
      setLiveOpen(false);
      toast.success(w.enabled ? (w.mode === "live" ? "Ativo em modo de produção." : "Ativo em modo de teste (só simula).") : "Workflow desativado.");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const duplicate = useMutation({
    mutationFn: () => api<WorkflowT>(`/workflows/${wf.id}/duplicate`, { method: "POST" }),
    onSuccess: (w) => nav(`/workflows/${w.id}`),
  });
  const del = useMutation({
    mutationFn: () => api(`/workflows/${wf.id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Workflow eliminado.");
      qc.invalidateQueries({ queryKey: ["workflows"] });
      nav("/workflows");
    },
  });

  const sel = nodes.find((n) => n.id === selected);
  const triggerSpec = cat.triggers.find((t) => t.key === trigger);

  return (
    <TriggerLabelCtx.Provider value={triggerLabel}>
      <div className="space-y-4">
        <PageHeader
          title={name || "Workflow"}
          subtitle={
            <span className="flex flex-wrap items-center gap-2">
              <Badge className={wf.enabled ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : ""}>{wf.enabled ? "Ativo" : "Inativo"}</Badge>
              <Badge className={wf.mode === "live" ? "bg-brand/15 text-brand" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}>
                {wf.mode === "live" ? "Modo de produção" : "Modo de teste (só simula)"}
              </Badge>
              <Badge>{CATEGORY_LABEL[wf.category]}</Badge>
              {wf.is_demo && <Badge className="bg-brand/15 text-brand">DEMONSTRAÇÃO</Badge>}
              <span className="text-xs text-muted">{wf.run_count} execuções · {wf.error_count} com erro</span>
            </span>
          }
          actions={
            <div className="flex flex-wrap gap-2">
              <Button variant="ghost" size="sm" onClick={() => nav("/workflows")}><ArrowLeft className="h-4 w-4" /> Voltar</Button>
              {isAdmin && (
                <>
                  <Button size="sm" onClick={() => save.mutate()} loading={save.isPending} disabled={!dirty && !save.isError}>
                    <Save className="h-4 w-4" /> Guardar
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => setTestOpen(true)} disabled={dirty}>
                    <FlaskConical className="h-4 w-4" /> Testar agora
                  </Button>
                  <Button variant="outline" size="sm" disabled={dirty} loading={state.isPending} onClick={() => state.mutate({ enabled: !wf.enabled })}>
                    <Power className="h-4 w-4" /> {wf.enabled ? "Desativar" : "Ativar"}
                  </Button>
                  {wf.mode === "test" ? (
                    <Button variant="outline" size="sm" disabled={dirty} onClick={() => setLiveOpen(true)}>
                      <Rocket className="h-4 w-4" /> Passar a produção
                    </Button>
                  ) : (
                    <Button variant="outline" size="sm" disabled={dirty} onClick={() => state.mutate({ mode: "test" })}>
                      <FlaskConical className="h-4 w-4" /> Voltar a teste
                    </Button>
                  )}
                  <Button variant="ghost" size="icon" title="Duplicar" onClick={() => duplicate.mutate()}><Copy className="h-4 w-4" /></Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    title="Eliminar"
                    onClick={() => window.confirm("Eliminar este workflow e o seu histórico de execuções?") && del.mutate()}
                  >
                    <Trash2 className="h-4 w-4 text-red-600" />
                  </Button>
                </>
              )}
            </div>
          }
        />

        <div className="grid gap-4 xl:grid-cols-[1fr_360px]">
          <Card className="overflow-hidden p-0">
            {isAdmin && (
              <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
                <span className="text-xs font-semibold text-muted">Adicionar bloco:</span>
                <Button size="sm" variant="outline" onClick={() => add("condition", { logic: "and", rules: [{ field: "source", op: "eq", value: "" }] })}>
                  <GitBranch className="h-4 w-4 text-sky-500" /> Condição
                </Button>
                <Select
                  className="h-8 w-56 text-xs"
                  value=""
                  onChange={(e) => e.target.value && add("action", { action: e.target.value, params: defaultParams(e.target.value) })}
                  aria-label="Adicionar ação"
                >
                  <option value="">+ Ação…</option>
                  {cat.actions.map((a) => (
                    <option key={a.key} value={a.key}>{a.label}</option>
                  ))}
                </Select>
                <Button size="sm" variant="outline" onClick={() => add("wait", { amount: 1, unit: "days" })}>
                  <Clock className="h-4 w-4 text-amber-500" /> Aguardar
                </Button>
                <span className="ml-auto text-[11px] text-muted">Ligue as saídas às entradas. Selecione e prima Delete para remover.</span>
              </div>
            )}
            <div className="h-[600px]" data-testid="wf-canvas">
              <ReactFlow
                nodes={nodes}
                edges={edges}
                nodeTypes={nodeTypes}
                onNodesChange={(c) => {
                  onNodesChange(c);
                  if (c.getByType("position").length || c.getByType("remove").length) setDirty(true);
                }}
                onEdgesChange={(c) => {
                  onEdgesChange(c);
                  if (c.getByType("remove").length) setDirty(true);
                }}
                onConnect={onConnect}
                onNodeClick={(_, n) => setSelected(n.id)}
                onPaneClick={() => setSelected(null)}
                nodesDraggable={isAdmin}
                nodesConnectable={isAdmin}
                elementsSelectable
                deleteKeyCode={isAdmin ? ["Delete", "Backspace"] : null}
                fitView
                fitViewOptions={{ padding: 0.2, maxZoom: 1 }}
                proOptions={{ hideAttribution: true }}
              >
                <Background gap={18} />
                <Controls showInteractive={false} />
                <MiniMap pannable zoomable className="!hidden md:!block" />
              </ReactFlow>
            </div>
          </Card>

          <Card className="space-y-3 p-4">
            {!sel || sel.type === "trigger" ? (
              <TriggerPanel
                cat={cat}
                readOnly={!isAdmin}
                name={name}
                setName={setName}
                description={description}
                setDescription={setDescription}
                category={category}
                setCategory={setCategory}
                trigger={trigger}
                setTrigger={(t) => {
                  setTrigger(t);
                  setConfig({});
                }}
                config={config}
                setConfig={setConfig}
                help={triggerSpec?.help}
              />
            ) : (
              <NodePanel key={sel.id} node={sel} cat={cat} readOnly={!isAdmin} onChange={(p) => updateData(sel.id, p)} onDelete={() => remove(sel.id)} />
            )}
          </Card>
        </div>

        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-semibold">Histórico de execuções</h3>
            <Button variant="ghost" size="sm" onClick={() => runs.refetch()}>Atualizar</Button>
          </div>
          <RunList runs={runs.data ?? []} loading={runs.isLoading} highlight={highlight} onOpen={(r) => setParams({ execucao: r.id })} />
        </Card>
      </div>

      <TestDialog open={testOpen} onOpenChange={setTestOpen} wf={wf} onDone={() => runs.refetch()} />
      <Dialog
        open={liveOpen}
        onOpenChange={setLiveOpen}
        title="Passar a modo de produção"
        description="Em produção, as ações passam a ser aplicadas aos dados reais do CRM."
        footer={
          <>
            <Button variant="ghost" onClick={() => setLiveOpen(false)}>Cancelar</Button>
            <Button onClick={() => state.mutate({ mode: "live" })} loading={state.isPending}>Autorizo o modo de produção</Button>
          </>
        }
      >
        <ul className="list-disc space-y-1 pl-5 text-sm">
          <li>Tarefas, tags, campos, responsáveis e cartões do Kanban serão alterados automaticamente.</li>
          <li>Emails e WhatsApp só saem se o canal também estiver em modo de produção e o contacto tiver consentimento; caso contrário ficam registados em modo de teste.</li>
          <li>Webhooks externos passam a ser chamados (assinados com HMAC).</li>
          <li>A autorização fica registada na auditoria em seu nome. Alterar o workflow por outro utilizador volta a colocá-lo em teste.</li>
        </ul>
        {wf.summary.has_external && (
          <p className="mt-3 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-800 dark:text-amber-300">
            Este workflow tem ações com envio externo (email, WhatsApp ou webhook).
          </p>
        )}
      </Dialog>
    </TriggerLabelCtx.Provider>
  );
}

function defaultParams(action: string): Record<string, unknown> {
  switch (action) {
    case "create_task":
      return { title: "Contactar {{contact.name}}", due_in_hours: 24, priority: "media", type: "tarefa", assign: "owner" };
    case "notify":
      return { title: "{{opportunity.title}}", body: "", recipients: "owner", severity: "info" };
    case "send_email":
      return { subject: "", body: "Olá {{contact.first_name}},\n\n", require_consent: true };
    case "send_whatsapp":
      return { template_name: "", language: "pt_PT", params: [], body: "", require_consent: true };
    case "add_tag":
    case "remove_tag":
      return { tag: "", target: "opportunity" };
    case "change_owner":
      return { mode: "user", user_id: "" };
    case "update_field":
      return { field: "priority", value: "alta" };
    case "webhook":
      return { url: "https://", include_contact: true };
    case "create_opportunity":
      return { pipeline_id: "", title: "{{contact.name}}", value: 0 };
    default:
      return {};
  }
}

// ---------------------------------------------------------------- Painéis

function TriggerPanel(props: {
  cat: Catalog;
  readOnly: boolean;
  name: string;
  setName: (v: string) => void;
  description: string;
  setDescription: (v: string) => void;
  category: WorkflowT["category"];
  setCategory: (v: WorkflowT["category"]) => void;
  trigger: string;
  setTrigger: (v: string) => void;
  config: Record<string, unknown>;
  setConfig: (v: Record<string, unknown>) => void;
  help?: string;
}) {
  const { cat, readOnly, config, setConfig } = props;
  const spec = cat.triggers.find((t) => t.key === props.trigger);
  const keys = spec?.config ?? [];
  const pipeline = cat.pipelines.find((p) => p.id === config.pipeline_id);
  const stages = pipeline ? pipeline.stages : cat.pipelines.flatMap((p) => p.stages.map((s) => ({ ...s, name: `${p.name} › ${s.name}` })));
  const set = (k: string, v: unknown) => setConfig({ ...config, [k]: v === "" ? undefined : v });
  const groups = [...new Set(cat.triggers.map((t) => t.group))];
  return (
    <fieldset disabled={readOnly} className="space-y-3">
      <h3 className="flex items-center gap-2 font-semibold"><Zap className="h-4 w-4 text-brand" /> Workflow e gatilho</h3>
      <Field label="Nome"><Input value={props.name} onChange={(e) => props.setName(e.target.value)} /></Field>
      <Field label="Descrição"><Textarea rows={2} value={props.description} onChange={(e) => props.setDescription(e.target.value)} /></Field>
      <Field label="Tipo">
        <Select value={props.category} onChange={(e) => props.setCategory(e.target.value as WorkflowT["category"])}>
          {cat.categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
        </Select>
      </Field>
      <Field label="Gatilho" hint={props.help}>
        <Select value={props.trigger} onChange={(e) => props.setTrigger(e.target.value)} aria-label="Gatilho">
          {groups.map((g) => (
            <optgroup key={g} label={g}>
              {cat.triggers.filter((t) => t.group === g).map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            </optgroup>
          ))}
        </Select>
      </Field>
      {keys.includes("pipeline_id") && (
        <Field label="Funil">
          <Select value={(config.pipeline_id as string) ?? ""} onChange={(e) => setConfig({ ...config, pipeline_id: e.target.value || undefined, stage_id: undefined, from_stage_id: undefined })}>
            <option value="">Todos os funis</option>
            {cat.pipelines.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
      )}
      {keys.includes("from_stage_id") && (
        <Field label="Coluna de origem">
          <Select value={(config.from_stage_id as string) ?? ""} onChange={(e) => set("from_stage_id", e.target.value)}>
            <option value="">Qualquer coluna</option>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
      )}
      {keys.includes("stage_id") && (
        <Field label={props.trigger === "opportunity.stage_changed" ? "Coluna de destino" : "Coluna"}>
          <Select value={(config.stage_id as string) ?? ""} onChange={(e) => set("stage_id", e.target.value)} aria-label="Coluna">
            <option value="">Qualquer coluna</option>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.name}{s.max_days ? ` (máx. ${s.max_days} d)` : ""}</option>)}
          </Select>
        </Field>
      )}
      {keys.includes("source") && <Field label="Origem (opcional)"><Input value={(config.source as string) ?? ""} onChange={(e) => set("source", e.target.value)} placeholder="ex.: google" /></Field>}
      {keys.includes("channel") && (
        <Field label="Canal">
          <Select value={(config.channel as string) ?? ""} onChange={(e) => set("channel", e.target.value)}>
            <option value="">Todos os canais</option>
            {[["whatsapp", "WhatsApp"], ["email", "Email"], ["messenger", "Messenger"], ["instagram", "Instagram"], ["webchat", "Chat do website"]].map(([k, l]) => (
              <option key={k} value={k}>{l}</option>
            ))}
          </Select>
        </Field>
      )}
      {keys.includes("min_score") && <Field label="Lead Scoring mínimo" hint="Dispara quando o valor ultrapassa este limiar."><Input type="number" min={0} max={100} value={(config.min_score as number) ?? ""} onChange={(e) => set("min_score", e.target.value ? Number(e.target.value) : "")} /></Field>}
      {keys.includes("hours") && <Field label="Horas sem interação"><Input type="number" min={1} value={(config.hours as number) ?? 48} onChange={(e) => set("hours", Number(e.target.value))} /></Field>}
      {keys.includes("days") && <Field label="Dias na coluna (vazio = máximo da coluna)"><Input type="number" min={1} value={(config.days as number) ?? ""} onChange={(e) => set("days", e.target.value ? Number(e.target.value) : "")} /></Field>}
      {keys.includes("max_rating") && <Field label="Só avaliações até (estrelas)"><Input type="number" min={1} max={5} value={(config.max_rating as number) ?? ""} onChange={(e) => set("max_rating", e.target.value ? Number(e.target.value) : "")} /></Field>}
      {keys.includes("threshold_pct") && <Field label="Variação para alerta (%)"><Input type="number" min={5} value={(config.threshold_pct as number) ?? 30} onChange={(e) => set("threshold_pct", Number(e.target.value))} /></Field>}
      {keys.includes("kinds") && (
        <Field label="Tipos de alerta (nenhum = todos)">
          <div className="space-y-1">
            {cat.marketing_alerts.map((k) => {
              const cur = (config.kinds as string[]) ?? [];
              return (
                <label key={k.key} className="flex items-start gap-2 text-xs">
                  <input type="checkbox" checked={cur.includes(k.key)} onChange={(e) => set("kinds", e.target.checked ? [...cur, k.key] : cur.filter((x) => x !== k.key))} />
                  {k.label}
                </label>
              );
            })}
          </div>
        </Field>
      )}
      <p className="rounded-lg bg-black/5 p-2 text-[11px] text-muted dark:bg-white/5">
        Proteção contra ciclos: máximo de {cat.limits.max_depth} automações encadeadas, um workflow não volta a correr na mesma cadeia e no máximo {cat.limits.max_runs_per_hour} execuções por hora para o mesmo registo.
      </p>
    </fieldset>
  );
}

function NodePanel({ node, cat, readOnly, onChange, onDelete }: { node: FlowNode; cat: Catalog; readOnly: boolean; onChange: (p: Partial<NodeData>) => void; onDelete: () => void }) {
  const d = node.data;
  const title = node.type === "condition" ? "Condição" : node.type === "wait" ? "Aguardar" : cat.actions.find((a) => a.key === d.action)?.label ?? "Ação";
  return (
    <fieldset disabled={readOnly} className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">{title}</h3>
        {!readOnly && (
          <Button variant="ghost" size="sm" onClick={onDelete}><Trash2 className="h-4 w-4 text-red-600" /> Remover</Button>
        )}
      </div>
      <Field label="Nome do bloco (opcional)"><Input value={d.label ?? ""} onChange={(e) => onChange({ label: e.target.value })} /></Field>
      {node.type === "condition" && <ConditionForm data={d} cat={cat} onChange={onChange} />}
      {node.type === "wait" && (
        <div className="grid grid-cols-2 gap-2">
          <Field label="Quantidade"><Input type="number" min={1} value={d.amount ?? 1} onChange={(e) => onChange({ amount: Number(e.target.value) })} /></Field>
          <Field label="Unidade">
            <Select value={d.unit ?? "hours"} onChange={(e) => onChange({ unit: e.target.value as NodeData["unit"] })}>
              <option value="minutes">Minutos</option>
              <option value="hours">Horas</option>
              <option value="days">Dias</option>
            </Select>
          </Field>
          <p className="col-span-2 text-[11px] text-muted">Em modo de teste a espera é apenas registada e o fluxo continua de imediato. Máximo {cat.limits.max_wait_days} dias.</p>
        </div>
      )}
      {node.type === "action" && <ActionForm action={d.action ?? ""} params={(d.params ?? {}) as Record<string, unknown>} cat={cat} onChange={(params) => onChange({ params })} />}
    </fieldset>
  );
}

function ConditionForm({ data, cat, onChange }: { data: NodeData; cat: Catalog; onChange: (p: Partial<NodeData>) => void }) {
  const rules = data.rules ?? [];
  const setRule = (i: number, patch: Partial<Rule>) => onChange({ rules: rules.map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  const stages = cat.pipelines.flatMap((p) => p.stages.map((s) => ({ id: s.id, name: `${p.name} › ${s.name}` })));
  return (
    <div className="space-y-2">
      <Field label="Ligação entre regras">
        <Select value={data.logic ?? "and"} onChange={(e) => onChange({ logic: e.target.value as "and" | "or" })}>
          <option value="and">E — todas as regras</option>
          <option value="or">OU — pelo menos uma</option>
        </Select>
      </Field>
      {rules.map((r, i) => {
        const f = cat.condition_fields.find((x) => x.key === r.field);
        const noValue = r.op === "empty" || r.op === "not_empty";
        const valueInput = () => {
          if (noValue) return null;
          if (f?.type === "bool")
            return (
              <Select value={r.value === "" || r.value == null ? "true" : String(r.value)} onChange={(e) => setRule(i, { value: e.target.value })}>
                <option value="true">Sim</option>
                <option value="false">Não</option>
              </Select>
            );
          if (r.field === "owner_id")
            return (
              <Select value={String(r.value ?? "")} onChange={(e) => setRule(i, { value: e.target.value })}>
                <option value="">—</option>
                {cat.users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </Select>
            );
          if (r.field === "stage_id")
            return (
              <Select value={String(r.value ?? "")} onChange={(e) => setRule(i, { value: e.target.value })}>
                <option value="">—</option>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            );
          if (r.field === "pipeline_id")
            return (
              <Select value={String(r.value ?? "")} onChange={(e) => setRule(i, { value: e.target.value })}>
                <option value="">—</option>
                {cat.pipelines.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            );
          return <Input value={String(r.value ?? "")} onChange={(e) => setRule(i, { value: e.target.value })} placeholder={f?.type === "date" ? "AAAA-MM-DD" : "valor"} />;
        };
        return (
          <div key={i} className="space-y-1.5 rounded-lg border p-2">
            <div className="flex gap-1.5">
              <Select className="h-9 text-xs" value={r.field} onChange={(e) => {
                const nf = cat.condition_fields.find((x) => x.key === e.target.value);
                setRule(i, { field: e.target.value, value: nf?.type === "bool" ? "true" : "" });
              }} aria-label="Campo">
                {cat.condition_fields.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
              </Select>
              <Button variant="ghost" size="icon" onClick={() => onChange({ rules: rules.filter((_, j) => j !== i) })} title="Remover regra">
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
            <Select className="h-9 text-xs" value={r.op} onChange={(e) => setRule(i, { op: e.target.value })} aria-label="Operador">
              {cat.operators.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
            </Select>
            {valueInput()}
          </div>
        );
      })}
      <Button variant="outline" size="sm" onClick={() => onChange({ rules: [...rules, { field: "value", op: "gt", value: "" }] })}>
        <Plus className="h-4 w-4" /> Regra
      </Button>
    </div>
  );
}

function Vars({ cat }: { cat: Catalog }) {
  return (
    <details className="text-[11px] text-muted">
      <summary className="cursor-pointer">Variáveis disponíveis</summary>
      <div className="mt-1 flex flex-wrap gap-1">
        {cat.variables.map((v) => <code key={v} className="rounded bg-black/5 px-1 dark:bg-white/10">{`{{${v}}}`}</code>)}
      </div>
    </details>
  );
}

function WebhookSecret() {
  const { id } = useParams();
  const [secret, setSecret] = useState<string | null>(null);
  const reveal = useMutation({
    mutationFn: () => api<{ secret: string }>(`/workflows/${id}/secret`),
    onSuccess: (r) => setSecret(r.secret),
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Não foi possível obter o segredo."),
  });
  if (!id) return null;
  return secret ? (
    <Field label="Segredo de assinatura" hint="Use-o no destino para validar o cabeçalho X-DX-Signature.">
      <Input readOnly value={secret} onFocus={(e) => e.currentTarget.select()} aria-label="Segredo de assinatura" />
    </Field>
  ) : (
    <Button variant="outline" size="sm" onClick={() => reveal.mutate()} disabled={reveal.isPending}>
      Ver segredo de assinatura
    </Button>
  );
}

function ActionForm({ action, params, cat, onChange }: { action: string; params: Record<string, unknown>; cat: Catalog; onChange: (p: Record<string, unknown>) => void }) {
  const p = params;
  const set = (k: string, v: unknown) => onChange({ ...p, [k]: v });
  const str = (k: string) => String(p[k] ?? "");
  const userSelect = (k: string) => (
    <Select value={str(k)} onChange={(e) => set(k, e.target.value)}>
      <option value="">—</option>
      {cat.users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
    </Select>
  );
  const consent = (
    <label className="flex items-center gap-2 text-xs">
      <input type="checkbox" checked={p.require_consent !== false} onChange={(e) => set("require_consent", e.target.checked)} />
      Exigir consentimento de marketing do contacto (recomendado)
    </label>
  );
  switch (action) {
    case "create_task":
      return (
        <div className="space-y-2">
          <Field label="Título"><Input value={str("title")} onChange={(e) => set("title", e.target.value)} /></Field>
          <Field label="Descrição"><Textarea rows={2} value={str("description")} onChange={(e) => set("description", e.target.value)} /></Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Prazo (horas)"><Input type="number" min={0} value={Number(p.due_in_hours ?? 24)} onChange={(e) => set("due_in_hours", Number(e.target.value))} /></Field>
            <Field label="Prioridade">
              <Select value={str("priority") || "media"} onChange={(e) => set("priority", e.target.value)}>
                <option value="baixa">Baixa</option><option value="media">Média</option><option value="alta">Alta</option>
              </Select>
            </Field>
            <Field label="Tipo">
              <Select value={str("type") || "tarefa"} onChange={(e) => set("type", e.target.value)}>
                <option value="tarefa">Tarefa</option><option value="chamada">Chamada</option><option value="email">Email</option><option value="lembrete">Lembrete</option>
              </Select>
            </Field>
            <Field label="Responsável">
              <Select value={str("assign") || "owner"} onChange={(e) => set("assign", e.target.value)}>
                <option value="owner">Comercial da oportunidade</option><option value="user">Utilizador específico</option>
              </Select>
            </Field>
          </div>
          {p.assign === "user" && <Field label="Utilizador">{userSelect("user_id")}</Field>}
          <Vars cat={cat} />
        </div>
      );
    case "notify":
      return (
        <div className="space-y-2">
          <Field label="Título"><Input value={str("title")} onChange={(e) => set("title", e.target.value)} /></Field>
          <Field label="Mensagem"><Textarea rows={3} value={str("body")} onChange={(e) => set("body", e.target.value)} /></Field>
          <Field label="Destinatários">
            <Select value={str("recipients") || "owner"} onChange={(e) => set("recipients", e.target.value)}>
              {cat.recipients.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
            </Select>
          </Field>
          {p.recipients === "user" && <Field label="Utilizador">{userSelect("user_id")}</Field>}
          <Field label="Tipo">
            <Select value={str("severity") || "info"} onChange={(e) => set("severity", e.target.value)}>
              <option value="info">Informação</option><option value="success">Sucesso</option><option value="warning">Aviso</option><option value="error">Erro</option>
            </Select>
          </Field>
          <p className="text-[11px] text-muted">As notificações ficam no centro de notificações do CRM (não são enviadas por email).</p>
          <Vars cat={cat} />
        </div>
      );
    case "send_email":
    case "send_whatsapp": {
      const kind = action === "send_email" ? "email" : "whatsapp";
      const chans = cat.channels.filter((c) => c.kind === kind);
      return (
        <div className="space-y-2">
          <p className="rounded-lg bg-amber-500/10 p-2 text-[11px] text-amber-800 dark:text-amber-300">
            Envio autorizado: só sai do CRM com o workflow e o canal em modo de produção. Em teste, a mensagem fica registada sem ser enviada.
          </p>
          <Field label="Canal">
            <Select value={str("channel_id")} onChange={(e) => set("channel_id", e.target.value || null)}>
              <option value="">Primeiro canal ativo</option>
              {chans.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.mode === "live" ? "produção" : "teste"})</option>)}
            </Select>
          </Field>
          {!chans.length && <p className="text-[11px] text-red-600">Não há canais de {kind === "email" ? "email" : "WhatsApp"} configurados.</p>}
          {kind === "email" ? (
            <>
              <Field label="Assunto"><Input value={str("subject")} onChange={(e) => set("subject", e.target.value)} /></Field>
              <Field label="Mensagem"><Textarea rows={5} value={str("body")} onChange={(e) => set("body", e.target.value)} /></Field>
            </>
          ) : (
            <>
              <Field label="Modelo aprovado (recomendado)" hint="Fora da janela de 24 h o WhatsApp só aceita modelos aprovados.">
                <Input value={str("template_name")} onChange={(e) => set("template_name", e.target.value)} placeholder="nome_do_modelo" />
              </Field>
              <Field label="Parâmetros do modelo (separados por ;)">
                <Input value={((p.params as string[]) ?? []).join(";")} onChange={(e) => set("params", e.target.value.split(";").map((x) => x.trim()).filter(Boolean))} />
              </Field>
              <Field label="Texto livre (só dentro das 24 h)"><Textarea rows={3} value={str("body")} onChange={(e) => set("body", e.target.value)} /></Field>
            </>
          )}
          {consent}
          <Vars cat={cat} />
        </div>
      );
    }
    case "activate_agent":
      return <p className="text-xs text-muted">Retoma o agente virtual (Rafael) para este contacto, se estiver em pausa. O agente continua a funcionar apenas pela API.</p>;
    case "add_tag":
    case "remove_tag":
      return (
        <div className="space-y-2">
          <Field label="Tag"><Input value={str("tag")} onChange={(e) => set("tag", e.target.value)} /></Field>
          <Field label="Aplicar a">
            <Select value={str("target") || "opportunity"} onChange={(e) => set("target", e.target.value)}>
              <option value="opportunity">Oportunidade</option><option value="contact">Contacto</option>
            </Select>
          </Field>
        </div>
      );
    case "change_owner": {
      const ids = (p.user_ids as string[]) ?? [];
      return (
        <div className="space-y-2">
          <Field label="Modo">
            <Select value={str("mode") || "user"} onChange={(e) => set("mode", e.target.value)}>
              <option value="user">Utilizador específico</option><option value="round_robin">Rotativo entre vários</option>
            </Select>
          </Field>
          {p.mode === "round_robin" ? (
            <div className="space-y-1">
              {cat.users.map((u) => (
                <label key={u.id} className="flex items-center gap-2 text-xs">
                  <input type="checkbox" checked={ids.includes(u.id)} onChange={(e) => set("user_ids", e.target.checked ? [...ids, u.id] : ids.filter((x) => x !== u.id))} /> {u.name}
                </label>
              ))}
            </div>
          ) : (
            <Field label="Utilizador">{userSelect("user_id")}</Field>
          )}
        </div>
      );
    }
    case "move_card":
      return (
        <Field label="Coluna de destino" hint="Respeita os campos obrigatórios da coluna; se faltarem, a execução falha sem mover.">
          <Select value={str("stage_id")} onChange={(e) => set("stage_id", e.target.value)} aria-label="Coluna de destino">
            <option value="">—</option>
            {cat.pipelines.map((pl) => (
              <optgroup key={pl.id} label={pl.name}>
                {pl.stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </optgroup>
            ))}
          </Select>
        </Field>
      );
    case "update_field":
      return (
        <div className="space-y-2">
          <Field label="Campo">
            <Select value={str("field")} onChange={(e) => set("field", e.target.value)}>
              {cat.updatable_fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
            </Select>
          </Field>
          <Field label="Novo valor">
            {p.field === "priority" ? (
              <Select value={str("value")} onChange={(e) => set("value", e.target.value)}>
                <option value="baixa">Baixa</option><option value="media">Média</option><option value="alta">Alta</option>
              </Select>
            ) : (
              <Input value={str("value")} onChange={(e) => set("value", e.target.value)} />
            )}
          </Field>
        </div>
      );
    case "webhook":
      return (
        <div className="space-y-2">
          <Field label="URL (HTTPS)" hint="Endereços internos ou privados são recusados."><Input value={str("url")} onChange={(e) => set("url", e.target.value)} /></Field>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={p.include_contact !== false} onChange={(e) => set("include_contact", e.target.checked)} /> Incluir dados do contacto
          </label>
          <p className="text-[11px] text-muted">POST JSON assinado com HMAC-SHA256 no cabeçalho X-DX-Signature. Só é chamado em modo de produção (nunca em demonstração).</p>
          <WebhookSecret />
        </div>
      );
    case "create_opportunity": {
      const pl = cat.pipelines.find((x) => x.id === p.pipeline_id);
      return (
        <div className="space-y-2">
          <Field label="Funil">
            <Select value={str("pipeline_id")} onChange={(e) => onChange({ ...p, pipeline_id: e.target.value, stage_id: null })}>
              <option value="">—</option>
              {cat.pipelines.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>
          <Field label="Coluna">
            <Select value={str("stage_id")} onChange={(e) => set("stage_id", e.target.value || null)}>
              <option value="">Primeira coluna</option>
              {(pl?.stages ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
          <Field label="Título"><Input value={str("title")} onChange={(e) => set("title", e.target.value)} /></Field>
          <Field label="Valor (EUR)"><Input type="number" min={0} value={Number(p.value ?? 0)} onChange={(e) => set("value", Number(e.target.value))} /></Field>
        </div>
      );
    }
    default:
      return null;
  }
}

// ---------------------------------------------------------------- Testar agora

interface OppItem { id: string; title: string; contact_name?: string; stage_name?: string }

function TestDialog({ open, onOpenChange, wf, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; wf: WorkflowT; onDone: () => void }) {
  const [search, setSearch] = useState("");
  const [result, setResult] = useState<RunT | null>(null);
  const opps = useQuery({
    queryKey: ["wf-test-opps", search],
    queryFn: () => api<{ items: OppItem[] }>("/opportunities", { query: { search, page_size: 8 } }),
    enabled: open,
  });
  const test = useMutation({
    mutationFn: (opportunity_id: string) => api<RunT>(`/workflows/${wf.id}/test`, { method: "POST", body: { opportunity_id } }),
    onSuccess: (r) => {
      setResult(r);
      onDone();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) setResult(null);
      }}
      title="Testar agora (simulação)"
      description="Corre o workflow sobre uma oportunidade real, mas só simula as ações: nada é alterado nem enviado."
      wide
    >
      {result ? (
        <div className="space-y-2">
          <RunList runs={[result]} loading={false} highlight={result.id} />
          <Button variant="outline" size="sm" onClick={() => setResult(null)}>Testar com outra oportunidade</Button>
        </div>
      ) : (
        <div className="space-y-2">
          <Input placeholder="Procurar oportunidade ou contacto…" value={search} onChange={(e) => setSearch(e.target.value)} />
          <div className="max-h-72 divide-y overflow-y-auto rounded-lg border">
            {opps.isLoading && <div className="p-3"><Spinner /></div>}
            {(opps.data?.items ?? []).map((o) => (
              <button key={o.id} className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-black/5 dark:hover:bg-white/5" onClick={() => test.mutate(o.id)} disabled={test.isPending}>
                <span>
                  <span className="font-medium">{o.title}</span>
                  <span className="ml-2 text-xs text-muted">{o.stage_name}</span>
                </span>
                <FlaskConical className="h-4 w-4 text-muted" />
              </button>
            ))}
            {opps.data && !opps.data.items.length && <div className="p-3 text-sm text-muted">Sem resultados.</div>}
          </div>
        </div>
      )}
    </Dialog>
  );
}


