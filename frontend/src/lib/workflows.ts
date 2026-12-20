// Tipos e utilitários das automações (Fase 8). Ver backend/app/services/workflows.py.

export type NodeKind = "trigger" | "condition" | "action" | "wait";

export interface Rule { field: string; op: string; value?: string | number | boolean | null }
export interface NodeData {
  label?: string;
  // condição
  logic?: "and" | "or";
  rules?: Rule[];
  // ação
  action?: string;
  params?: Record<string, unknown>;
  // aguardar
  amount?: number;
  unit?: "minutes" | "hours" | "days";
  [k: string]: unknown;
}
export interface GraphNode { id: string; type: NodeKind; position: { x: number; y: number }; data: NodeData }
export interface GraphEdge { id: string; source: string; target: string; sourceHandle?: string | null }
export interface Graph { nodes: GraphNode[]; edges: GraphEdge[] }

export interface WorkflowT {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  category: "workflow" | "follow_up" | "coluna" | "alerta";
  trigger_type: string;
  trigger_label: string | null;
  trigger_config: Record<string, unknown>;
  graph: Graph;
  summary: { nodes: number; actions: string[]; has_external: boolean };
  enabled: boolean;
  mode: "test" | "live";
  run_count: number;
  error_count: number;
  last_run_at: string | null;
  last_error: string | null;
  activated_at: string | null;
  is_demo: boolean;
  waiting?: number;
  created_at: string;
  updated_at: string;
}

export interface RunStep { node_id: string | null; type: NodeKind | null; label: string; status: string; detail: string; at: string }
export interface RunT {
  id: string;
  workflow_id: string;
  workflow_name: string | null;
  trigger_type: string;
  trigger_label: string | null;
  status: "running" | "waiting" | "completed" | "failed" | "blocked" | "cancelled";
  mode: "test" | "live";
  manual: boolean;
  contact_id: string | null;
  opportunity_id: string | null;
  steps: RunStep[];
  error: string | null;
  depth: number;
  resume_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  is_demo: boolean;
}

export interface Catalog {
  triggers: { key: string; label: string; group: string; config: string[]; help?: string }[];
  actions: { key: string; label: string; module?: string; external?: boolean }[];
  condition_fields: { key: string; label: string; type: "number" | "text" | "list" | "bool" | "date" }[];
  operators: { key: string; label: string }[];
  updatable_fields: { key: string; label: string }[];
  marketing_alerts: { key: string; label: string }[];
  recipients: { key: string; label: string }[];
  variables: string[];
  templates: { key: string; name: string; description: string; category: string; trigger_type: string; needs_stage: boolean }[];
  categories: { key: string; label: string }[];
  limits: { max_nodes: number; max_depth: number; max_runs_per_hour: number; max_wait_days: number };
  pipelines: { id: string; name: string; stages: { id: string; name: string; kind: string; max_days: number | null }[] }[];
  channels: { id: string; name: string; kind: "email" | "whatsapp"; mode: "test" | "live"; is_demo: boolean }[];
  users: { id: string; name: string; role: string }[];
}

export const RUN_STATUS: Record<RunT["status"], { label: string; cls: string }> = {
  running: { label: "A correr", cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300" },
  waiting: { label: "Em espera", cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300" },
  completed: { label: "Concluída", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" },
  failed: { label: "Falhou", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
  blocked: { label: "Bloqueada (ciclo)", cls: "bg-purple-500/15 text-purple-700 dark:text-purple-300" },
  cancelled: { label: "Cancelada", cls: "bg-zinc-500/15 text-zinc-700 dark:text-zinc-300" },
};

export const STEP_STATUS: Record<string, string> = {
  ok: "Executado",
  simulated: "Simulado",
  waiting: "Em espera",
  error: "Erro",
  blocked: "Bloqueado",
  cancelled: "Cancelado",
};

export const CATEGORY_LABEL: Record<WorkflowT["category"], string> = {
  workflow: "Workflow",
  follow_up: "Follow-up",
  coluna: "Coluna do Kanban",
  alerta: "Alerta",
};

export const UNIT_LABEL = { minutes: "minuto(s)", hours: "hora(s)", days: "dia(s)" } as const;

let seq = 0;
export const newId = (prefix: string) => `${prefix}${Date.now().toString(36)}${(seq++).toString(36)}`;

export function nodeSummary(n: { type: NodeKind; data: NodeData }, cat?: Catalog | null): string {
  const d = n.data;
  if (n.type === "condition") {
    const rules = d.rules ?? [];
    if (!rules.length) return "Sem regras";
    const f = (k: string) => cat?.condition_fields.find((x) => x.key === k)?.label ?? k;
    const o = (k: string) => cat?.operators.find((x) => x.key === k)?.label ?? k;
    return rules
      .map((r) => `${f(r.field)} ${o(r.op)}${r.op === "empty" || r.op === "not_empty" ? "" : ` «${r.value ?? ""}»`}`)
      .join(d.logic === "or" ? " OU " : " E ");
  }
  if (n.type === "wait") return `Aguardar ${d.amount ?? 1} ${UNIT_LABEL[d.unit ?? "hours"]}`;
  if (n.type === "action") {
    const p = (d.params ?? {}) as Record<string, unknown>;
    const first = (p.title ?? p.subject ?? p.tag ?? p.template_name ?? p.url ?? p.field ?? "") as string;
    return first ? String(first).slice(0, 60) : "Configurar…";
  }
  return "";
}
