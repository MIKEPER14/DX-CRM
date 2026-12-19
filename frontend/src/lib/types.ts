export type Role = "super_admin" | "account_manager" | "client_admin" | "sales" | "viewer";

export interface TenantSummary {
  id: string;
  name: string;
  slug: string;
  is_demo: boolean;
  logo_url: string | null;
}
export interface Me {
  id: string;
  email: string;
  name: string;
  role: Role;
  tenant_id: string | null;
  tenants: TenantSummary[];
}
export interface Stage {
  id: string;
  pipeline_id: string;
  name: string;
  color: string;
  position: number;
  kind: "open" | "won" | "lost";
  milestone: string | null;
  probability: number;
  max_days: number | null;
  required_fields: string[];
  loss_reasons: string[];
  default_owner_id: string | null;
  archived: boolean;
}
export interface Pipeline {
  id: string;
  tenant_id: string;
  name: string;
  is_default: boolean;
  archived: boolean;
  card_fields: string[];
  allowed_user_ids: string[];
  is_demo: boolean;
  stages: Stage[];
}
export interface Opportunity {
  id: string;
  tenant_id: string;
  title: string;
  contact_id: string;
  contact_name: string | null;
  company_id: string | null;
  company_name: string | null;
  email: string | null;
  phone: string | null;
  pipeline_id: string;
  stage_id: string;
  stage_name?: string;
  stage_color?: string;
  value: number;
  weighted_value: number;
  owner_id: string | null;
  owner_name: string | null;
  status: "open" | "won" | "lost";
  source: string | null;
  campaign: string | null;
  priority: "baixa" | "media" | "alta";
  lead_score: number | null;
  tags: string[];
  lost_reason: string | null;
  next_action: string | null;
  next_action_at: string | null;
  expected_close_date: string | null;
  unread_messages: number;
  position: number;
  stage_entered_at: string;
  days_in_stage: number | null;
  last_interaction_at: string | null;
  closed_at: string | null;
  overdue: boolean;
  attribution: Record<string, string>;
  custom: CustomValues;
  ai_qualification: Record<string, unknown>;
  version: number;
  is_demo: boolean;
  created_at: string;
}
export interface ColumnStats {
  count: number;
  total_value: number;
  weighted_value: number;
  avg_days: number;
  overdue: number;
}
export interface Board {
  pipeline: { id: string; name: string; card_fields: string[]; is_demo: boolean };
  columns: { stage: Stage; stats: ColumnStats; cards: Opportunity[] }[];
  totals: { count: number; open_value: number; forecast: number };
}
export interface Lead {
  id: string;
  contact_id: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  company_name: string | null;
  opportunity_id: string | null;
  status: string;
  source: string;
  channel: string;
  agent: string | null;
  campaign: string | null;
  form_name: string | null;
  message: string | null;
  service: string | null;
  budget: number | null;
  attribution: Record<string, string>;
  qualification: Record<string, unknown>;
  lead_score: number | null;
  owner_id: string | null;
  owner_name: string | null;
  received_at: string;
  first_contacted_at: string | null;
  lost_reason: string | null;
  is_demo: boolean;
}
export interface Contact {
  id: string;
  first_name: string;
  last_name: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  whatsapp: string | null;
  company_id: string | null;
  company_name: string | null;
  nif: string | null;
  website: string | null;
  location: string | null;
  postal_code: string | null;
  sector: string | null;
  tags: string[];
  notes: string | null;
  custom: CustomValues;
  consent_marketing: boolean | null;
  consent_at: string | null;
  first_source: string | null;
  last_source: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
export interface HistoryItem {
  id: string;
  type: string;
  data: Record<string, unknown>;
  user_name: string | null;
  created_at: string;
  opportunity_id?: string | null;
}

export type CustomValue = string | number | boolean | string[] | null;
export type CustomValues = Record<string, CustomValue>;
export type CustomEntity = "contact" | "company" | "opportunity";
export type CustomFieldType =
  | "text"
  | "textarea"
  | "number"
  | "currency"
  | "date"
  | "select"
  | "multiselect"
  | "checkbox"
  | "url"
  | "formula";
export interface CustomField {
  id: string;
  entity: CustomEntity;
  key: string;
  label: string;
  type: CustomFieldType;
  options: string[];
  formula: string | null;
  required: boolean;
  hidden: boolean;
  archived: boolean;
  position: number;
  pipeline_id: string | null;
  is_demo: boolean;
}
export interface Company {
  id: string;
  tenant_id: string;
  name: string;
  nif: string | null;
  website: string | null;
  email: string | null;
  phone: string | null;
  sector: string | null;
  size: string | null;
  location: string | null;
  postal_code: string | null;
  owner_id: string | null;
  owner_name: string | null;
  tags: string[];
  notes: string | null;
  custom: CustomValues;
  is_demo: boolean;
  created_at: string;
  contacts_count?: number;
  open_opportunities?: number;
  open_value?: number;
  won_value?: number;
}
export interface UserRow {
  id: string;
  name: string;
  email: string;
  role: Role;
  tenant_id: string | null;
  is_active: boolean;
}

// ---------- Fase 3: tarefas, reuniões, relatórios e objetivos ----------
export type TaskType = "tarefa" | "chamada" | "email" | "lembrete";
export type Priority = "baixa" | "media" | "alta";
export type TaskStatus = "pendente" | "concluida" | "cancelada";
export type Recurrence = "daily" | "weekly" | "monthly";
export interface Task {
  id: string;
  title: string;
  description: string | null;
  type: TaskType;
  priority: Priority;
  status: TaskStatus;
  due_at: string | null;
  overdue: boolean;
  owner_id: string | null;
  owner_name: string | null;
  contact_id: string | null;
  contact_name: string | null;
  opportunity_id: string | null;
  opportunity_title: string | null;
  recurrence: Recurrence | null;
  recurrence_until: string | null;
  completed_at: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface TaskList {
  items: Task[];
  total: number;
  page: number;
  page_size: number;
  counts: { overdue: number; today: number; open: number };
}
export type MeetingStatus = "agendada" | "realizada" | "cancelada" | "falta";
export interface Meeting {
  id: string;
  title: string;
  description: string | null;
  location: string | null;
  meeting_url: string | null;
  starts_at: string;
  ends_at: string;
  status: MeetingStatus;
  outcome: string | null;
  owner_id: string | null;
  owner_name: string | null;
  contact_id: string | null;
  contact_name: string | null;
  opportunity_id: string | null;
  opportunity_title: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface Goal {
  id: string;
  metric: string;
  metric_label: string;
  period_type: "month" | "quarter" | "year";
  period_start: string;
  period_end: string;
  target: number;
  actual: number;
  progress_pct: number | null;
  owner_id: string | null;
  owner_name: string | null;
  is_demo: boolean;
}
export type KpiFormat = "int" | "eur" | "pct" | "hours" | "ratio" | "num";
export interface ReportCatalog {
  kpis: { key: string; label: string; format: KpiFormat; group: string }[];
  charts: { key: string; label: string }[];
  tables: { key: string; label: string }[];
  goal_metrics: { key: string; label: string }[];
}
export type ReportBlock =
  | { type: "kpis"; title?: string; keys: string[] }
  | { type: "chart"; title?: string; chart: string }
  | { type: "table"; title?: string; table: string }
  | { type: "text"; title?: string; text: string };
export interface ReportConfig {
  period: { preset: string; from?: string; to?: string };
  compare: "previous" | "yoy" | "none";
  filters: Record<string, string>;
  blocks: ReportBlock[];
}
export interface ReportTemplate {
  id: string;
  name: string;
  description: string | null;
  config: ReportConfig;
  logo: string | null;
  created_by: string | null;
  created_by_name: string | null;
  is_demo: boolean;
  updated_at: string | null;
}
export interface ReportTenantResult {
  tenant_id: string;
  tenant_name: string;
  is_demo: boolean;
  kpis: Record<string, unknown> & { marketing: Record<string, number | null> | null };
  compare?: { from: string; to: string; kpis: Record<string, unknown> & { marketing: Record<string, number | null> | null }; delta_pct: Record<string, unknown> };
  charts: Record<string, unknown>;
  tables: Record<string, Record<string, unknown>[]>;
}
export interface ReportResult {
  name: string;
  period: { from: string; to: string };
  compare: { from: string; to: string } | null;
  generated_at: string;
  config: ReportConfig;
  tenants: ReportTenantResult[];
}
export interface ProfitRow {
  source: string;
  campaign: string | null;
  spend: number;
  impressions: number;
  clicks: number;
  platform_conversions: number;
  leads: number;
  won: number;
  revenue: number;
  cpl: number | null;
  cpa: number | null;
  roas: number | null;
  conversion_rate: number | null;
}
