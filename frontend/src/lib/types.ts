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
