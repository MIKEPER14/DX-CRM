export type Role = "super_admin" | "account_manager" | "client_admin" | "sales" | "viewer";

export interface TenantSummary {
  id: string;
  name: string;
  slug: string;
  is_demo: boolean;
  logo_url: string | null;
  plan?: string;
  modules?: string[];
}
export interface Me {
  id: string;
  email: string;
  name: string;
  role: Role;
  tenant_id: string | null;
  tenants: TenantSummary[];
  mfa_enabled: boolean;
  mfa_setup_required: boolean;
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
  attribution: Attribution;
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
  attribution: Attribution;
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
  anonymized_at?: string | null;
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
  | "file"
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

// ---------------------------------------------------------------- Fase 4

export interface Touch {
  source: string;
  utm_campaign?: string | null;
  utm_medium?: string | null;
  landing_page?: string | null;
  referrer?: string | null;
  at?: string | null;
}
/** Atribuição: valores simples (utm_*, gclid…) e, com o tracking DX, a primeira e a última visita. */
export type Attribution = Record<string, string | Touch | undefined> & { first_touch?: Touch; last_touch?: Touch };

export interface DxDocument {
  id: string;
  filename: string;
  content_type: string;
  size: number;
  category: string | null;
  contact_id: string | null;
  company_id: string | null;
  opportunity_id: string | null;
  uploaded_by: string | null;
  uploaded_by_name: string | null;
  is_demo: boolean;
  created_at: string;
}

export interface ProposalItem {
  description: string;
  quantity: number;
  unit_price: number;
  discount_pct: number;
  vat_rate: number;
  net?: number;
  vat?: number;
  total?: number;
}
export type ProposalStatus = "rascunho" | "enviada" | "aceite" | "recusada";
export interface Proposal {
  id: string;
  number: string;
  title: string;
  status: ProposalStatus;
  effective_status: ProposalStatus | "expirada";
  opportunity_id: string;
  opportunity_title: string | null;
  contact_id: string | null;
  contact_name: string | null;
  issue_date: string;
  valid_until: string | null;
  items: ProposalItem[];
  subtotal: number;
  discount_total: number;
  vat_total: number;
  total: number;
  notes: string | null;
  terms: string | null;
  sent_at: string | null;
  decided_at: string | null;
  decision_note: string | null;
  created_by_name: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface ProposalList {
  items: Proposal[];
  total: number;
  summary: Record<string, { count: number; total: number }>;
}

export interface FormFieldDef {
  key: string;
  label: string;
  type: "text" | "email" | "tel" | "textarea" | "select" | "number" | "checkbox";
  required: boolean;
  options: string[];
  placeholder?: string | null;
}
export interface LeadForm {
  id: string;
  name: string;
  title: string | null;
  description: string | null;
  fields: FormFieldDef[];
  submit_label: string;
  success_message: string;
  redirect_url: string | null;
  consent_text: string | null;
  consent_required: boolean;
  allowed_domains: string[];
  pipeline_id: string;
  stage_id: string;
  default_tags: string[];
  assign_owner_ids: string[];
  is_active: boolean;
  is_demo: boolean;
  public_key: string;
  submissions: number;
  last_submission_at: string | null;
  page_url: string;
  embed_code: string;
  iframe_code: string;
}

export interface TrackingSite {
  id: string;
  name: string;
  public_key: string;
  allowed_domains: string[];
  require_consent: boolean;
  is_active: boolean;
  is_demo: boolean;
  snippet: string;
  touches: number;
  linked_touches: number;
  last_touch_at: string | null;
}
export interface TrackingTouch {
  id: string;
  site_id: string;
  visitor_id: string;
  source: string;
  attribution: Record<string, string>;
  consent: { analytics?: boolean; ads?: boolean };
  contact_id: string | null;
  contact_name: string | null;
  is_demo: boolean;
  occurred_at: string;
}

export interface AgentKey {
  id: string;
  name: string;
  agent: string;
  key_prefix: string;
  scopes: string[];
  pipeline_id: string | null;
  stage_id: string | null;
  assign_owner_ids: string[];
  is_active: boolean;
  is_demo: boolean;
  last_used_at: string | null;
  created_at: string;
  token?: string;
}
export interface AgentAction {
  id: string;
  agent: string;
  key_name: string | null;
  action: string;
  status: "ok" | "denied" | "error";
  request: Record<string, unknown>;
  result: Record<string, unknown>;
  error: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface AgentConversation {
  id: string;
  agent: string;
  conversation_id: string;
  contact_id: string | null;
  contact_name: string | null;
  opportunity_id: string | null;
  paused: boolean;
  paused_by_name: string | null;
  paused_at: string | null;
  updated_at: string | null;
}

export interface ConversionSettings {
  google_enabled: boolean;
  google_customer_id: string | null;
  google_action_qualified: string | null;
  google_action_won: string | null;
  meta_enabled: boolean;
  meta_pixel_id: string | null;
  meta_event_qualified: string;
  meta_event_won: string;
  meta_capi_token_set: boolean;
  meta_test_event_code: string | null;
  mode: "test" | "live";
  live_available: boolean;
  live_problems: string[];
  live_note: string;
}
export interface ConversionEvent {
  id: string;
  platform: "google_ads" | "meta";
  platform_label: string;
  event: "qualified" | "won";
  event_label: string;
  event_key: string;
  opportunity_id: string | null;
  opportunity_title: string | null;
  contact_name: string | null;
  value: number | null;
  status: "test" | "skipped" | "pending_credentials" | "queued" | "sent" | "error";
  reason: string | null;
  payload: Record<string, unknown>;
  is_demo: boolean;
  occurred_at: string;
  attempts: number;
  sent_at: string | null;
  response: Record<string, unknown> | null;
}

// ---------------------------------------------------------------- Fase 5: ligações diretas e marketing

export type ProviderKey = "google" | "meta" | "microsoft";
export interface ProviderStatus {
  configured: boolean;
  missing: string[];
  redirect_uri: string;
  ads_missing?: string[];
  ads_login_customer_id?: string | null;
}
export interface IntegrationConnection {
  id: string;
  provider: ProviderKey;
  purpose: "marketing" | "calendar";
  account_email: string | null;
  account_name: string | null;
  scopes: string[];
  status: "active" | "error" | "revoked";
  last_error: string | null;
  user_id: string | null;
  created_at: string | null;
}
export interface IntegrationAsset {
  id: string;
  connection_id: string;
  kind: string;
  kind_label: string;
  external_id: string;
  name: string;
  parent_id: string | null;
  settings: Record<string, unknown>;
  enabled: boolean;
  last_sync_at: string | null;
  last_status: string | null;
  last_error: string | null;
}
export interface IntegrationsOverview {
  providers: Record<ProviderKey, ProviderStatus>;
  kinds: Record<string, string>;
  provider_kinds: Record<string, string[]>;
  sync_interval_minutes: number;
  connections: IntegrationConnection[];
  assets: IntegrationAsset[];
}
export interface SyncRun {
  id: string;
  asset_id: string | null;
  asset_name: string | null;
  kind: string;
  kind_label: string;
  trigger: string;
  status: "running" | "ok" | "error";
  rows: number;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}
export interface CatalogItem {
  key: string;
  name: string;
  category: string;
  phase: number;
  status: "available" | "pending" | "planned" | "connected";
  description: string;
  missing?: string[];
}
export interface MarketingAssetRef {
  id: string;
  name: string;
  enabled: boolean;
  last_sync_at: string | null;
  last_status: string | null;
  last_error: string | null;
}
export interface AdsMetrics {
  spend: number;
  impressions: number;
  clicks: number;
  conversions: number;
  conversion_value: number;
  ctr: number | null;
  cpc: number | null;
  cost_per_conversion: number | null;
  roas: number | null;
}
export interface AdsReport {
  connected: boolean;
  assets: MarketingAssetRef[];
  start: string;
  end: string;
  total: AdsMetrics & { has_demo: boolean; crm_leads: number; cpl_crm: number | null };
  daily: (AdsMetrics & { day: string })[];
  campaigns: (AdsMetrics & { platform: string; platform_label: string; campaign: string; is_demo: boolean })[];
}
export interface Ga4Metrics {
  sessions: number;
  users: number;
  new_users: number;
  engaged_sessions: number;
  engagement_rate: number | null;
  key_events: number;
  revenue: number;
}
export interface Ga4Report {
  connected: boolean;
  assets: MarketingAssetRef[];
  start: string;
  end: string;
  total: Ga4Metrics;
  daily: (Ga4Metrics & { day: string })[];
  channels: (Ga4Metrics & { channel: string })[];
}
export interface GscReport {
  connected: boolean;
  assets: MarketingAssetRef[];
  start: string;
  end: string;
  total: { clicks: number; impressions: number; ctr: number | null; position: number | null };
  daily: { day: string; clicks: number; impressions: number; position: number | null }[];
  queries: { query: string; clicks: number; impressions: number; ctr: number | null; position: number | null }[];
}
export interface GbpReport {
  connected: boolean;
  assets: MarketingAssetRef[];
  start: string;
  end: string;
  labels: Record<string, string>;
  totals: Record<string, number>;
  daily: ({ day: string } & Record<string, number | string>)[];
  reviews_summary: { average: number | null; count: number };
  reviews: { id: string; location: string | null; rating: number; comment: string | null; reviewer: string | null; reply: string | null; created_at: string | null }[];
}
export interface SocialReport {
  connected: boolean;
  accounts: (MarketingAssetRef & { kind: "fb_page" | "ig_account"; followers: number | null; history: { day: string; followers: number }[] })[];
}
export interface MarketingOverview {
  start: string;
  end: string;
  ads: { connected: boolean; total: AdsReport["total"]; by_platform: { platform: string; platform_label: string; spend: number; clicks: number; conversions: number; is_demo: boolean }[] };
  ga4: { connected: boolean; total: Ga4Metrics; channels: Ga4Report["channels"] };
  search_console: { connected: boolean; total: GscReport["total"] };
  business_profile: { connected: boolean; totals: Record<string, number>; reviews_summary: GbpReport["reviews_summary"] };
  leads_by_source: { source: string; count: number }[];
}

// ---------- Fase 6: caixa de entrada omnicanal ----------
export type ChannelKind = "whatsapp" | "messenger" | "instagram" | "email" | "webchat";
export interface ChannelBrief {
  id: string;
  kind: ChannelKind;
  kind_label: string;
  name: string;
  mode: "test" | "live";
  enabled: boolean;
  is_demo: boolean;
}
export interface ConversationRow {
  id: string;
  tenant_id: string;
  channel: ChannelBrief | null;
  contact_id: string | null;
  contact_name: string | null;
  opportunity_id: string | null;
  display_name: string;
  subject: string | null;
  status: "open" | "pending" | "closed";
  assigned_user_id: string | null;
  assigned_user_name: string | null;
  handled_by: "human" | "agent";
  agent: string | null;
  unread_count: number;
  opted_out: boolean;
  last_message_at: string | null;
  last_inbound_at: string | null;
  last_preview: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface InboxAttachment {
  document_id?: string;
  filename: string;
  content_type?: string | null;
  size?: number;
  note?: string;
  unsupported?: boolean;
}
export interface InboxMessage {
  id: string;
  conversation_id: string;
  direction: "in" | "out" | "note";
  sender: "contact" | "user" | "agent" | "system" | "automation";
  user_name: string | null;
  body: string | null;
  template: { name: string; language: string; params: string[] } | null;
  attachments: InboxAttachment[];
  status: string;
  error: string | null;
  is_demo: boolean;
  created_at: string;
}
export interface InboxTemplate {
  name: string;
  language: string;
  category: string | null;
  status: string | null;
  params: number;
  text: string | null;
}
export interface ConversationDetail extends ConversationRow {
  messages: InboxMessage[];
  contact: { id: string; full_name: string; email: string | null; phone: string | null; whatsapp: string | null; company_name: string | null; tags: string[]; consent_marketing: boolean | null; first_source: string | null; is_demo: boolean } | null;
  opportunity: { id: string; title: string; value: number; status: string; stage: string | null; stage_color: string | null; pipeline_id: string; owner_name: string | null; tags: string[]; lead_score: number | null; source: string | null } | null;
  other_conversations: ConversationRow[];
  window: { free_text: boolean; template_only: boolean; tag: string | null; reason: string | null; free_until: string | null };
  mode_note: string | null;
  templates: InboxTemplate[];
  attachments_supported: boolean;
  agent_paused: boolean;
}
export interface InboxCounts {
  by_kind: Record<string, { open: number; unread: number }>;
  unread: number;
  mine: number;
  unassigned: number;
}
export interface QuickReply {
  id: string;
  shortcut: string;
  title: string;
  body: string;
}
export interface ChannelField {
  key: string;
  label: string;
  type?: "number" | "textarea" | "list" | "bool";
  required?: boolean;
  secret?: boolean;
  help?: string;
}
export interface ChannelAdmin {
  id: string;
  tenant_id: string;
  kind: ChannelKind;
  kind_label: string;
  name: string;
  external_id: string;
  config: Record<string, unknown>;
  secrets_set: Record<string, boolean>;
  mode: "test" | "live";
  enabled: boolean;
  status: string;
  last_error: string | null;
  last_poll_at: string | null;
  is_demo: boolean;
  missing: string[];
  live_available: boolean;
  conversations: number;
  create_leads: boolean;
  snippet: string | null;
  templates: number | null;
  created_at: string;
}
export interface ChannelKinds {
  kinds: { kind: ChannelKind; label: string; fields: ChannelField[] }[];
  webhook: { callback_url: string; verify_token_set: boolean; app_secret_set: boolean; fields: Record<string, string[]>; public_note: string };
}
export interface HistoryMessage extends InboxMessage {
  channel: ChannelBrief;
  display_name: string | null;
  contact_id: string | null;
}
