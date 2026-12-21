import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Hand, Mail, Phone, Play, Save, Trophy } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Badge, Button, Drawer, Empty, Field, Input, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { CHANNEL_LABELS, LEAD_STATUS, SOURCE_LABELS, fmtDate, fmtDateTime, fmtEUR, label } from "@/lib/format";
import { useCustomFields, useFacets } from "@/lib/hooks";
import type { Company, Contact, CustomField, CustomValues, HistoryItem, Lead, Opportunity, Paged } from "@/lib/types";
import { CustomFieldsForm, editableValues, fieldErrors } from "@/components/custom/CustomFieldsForm";
import { useSession } from "@/state/session";
import { ContactConversations } from "@/components/inbox/ContactConversations";
import { ContactAgenda } from "@/components/agenda/ContactAgenda";
import { MEETING_STATUS_LABELS } from "@/components/agenda/AgendaDialogs";
import type { MeetingStatus, Touch } from "@/lib/types";
import { DocumentsPanel } from "@/components/documents/DocumentsPanel";
import { ContactProposals } from "@/components/proposals/ContactProposals";
import { ContactAi } from "@/components/ai/ContactAi";
import { GdprPanel } from "@/components/security/GdprPanel";

interface Ficha {
  contact: Contact;
  fields: CustomField[];
  leads: Lead[];
  opportunities: (Opportunity & { stage_name: string })[];
  history: HistoryItem[];
}
type TabKey =
  | "geral"
  | "historico"
  | "conversas"
  | "oportunidades"
  | "tarefas"
  | "reunioes"
  | "documentos"
  | "propostas"
  | "vendas"
  | "ia"
  | "origem"
  | "consentimentos";

/** Separadores cujos módulos chegam em fases seguintes: mensagem informativa, sem botões. */
const PLANNED_TABS: Partial<Record<TabKey, { title: string; phase: number; icon: React.ReactNode }>> = {};

const HISTORY_LABEL: Record<string, string> = {
  stage_changed: "Mudança de fase",
  created: "Oportunidade criada",
  lead_received: "Nova entrada (lead)",
  note: "Nota interna",
  updated: "Oportunidade atualizada",
  lead_updated: "Lead atualizada",
  contact_updated: "Contacto atualizado",
  task_created: "Tarefa criada",
  task_completed: "Tarefa concluída",
  meeting_scheduled: "Reunião agendada",
  meeting_status: "Reunião atualizada",
  proposal_created: "Proposta criada",
  proposal_sent: "Proposta enviada",
  proposal_accepted: "Proposta aceite",
  proposal_rejected: "Proposta recusada",
  proposal_reopened: "Proposta reaberta (rascunho)",
  document_added: "Documento adicionado",
  document_deleted: "Documento eliminado",
  agent_qualified: "Qualificação por agente IA",
  agent_scored: "Pontuação alterada por agente IA",
  agent_assigned: "Atribuição feita por agente IA",
  meeting_requested: "Pedido de reunião (agente IA)",
  agent_paused: "Conversa assumida por comercial (agente em pausa)",
  agent_resumed: "Agente IA retomado",
};

const toLocalInput = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

function describe(h: HistoryItem) {
  const d = h.data as Record<string, string | boolean | null>;
  switch (h.type) {
    case "stage_changed":
      return `${d.from_stage ?? "—"} → ${d.to_stage}${d.lost_reason ? ` (motivo: ${d.lost_reason})` : ""}${d.reason ? ` · ${d.reason}` : ""}`;
    case "lead_received":
      return `${label(SOURCE_LABELS, d.source as string)} via ${label(CHANNEL_LABELS, d.channel as string)}${d.agent ? ` · agente ${d.agent}` : ""}${d.new_opportunity === false ? " · associada à oportunidade existente" : ""}`;
    case "note":
      return String(d.text ?? "");
    case "created":
      return `Fase inicial: ${d.stage ?? "—"}`;
    case "task_created":
      return `${d.title}${d.due_at ? ` · até ${fmtDateTime(String(d.due_at))}` : ""}`;
    case "task_completed":
      return String(d.title ?? "");
    case "meeting_scheduled":
      return `${d.title} · ${fmtDateTime(String(d.starts_at))}`;
    case "meeting_status":
      return `${d.title}: ${MEETING_STATUS_LABELS[d.from as MeetingStatus] ?? d.from} → ${MEETING_STATUS_LABELS[d.to as MeetingStatus] ?? d.to}`;
    case "updated":
      return d.by_agent ? `agente ${d.by_agent}: ${(d.fields as unknown as string[] | undefined)?.join(", ") ?? ""}` : Object.keys(d).join(", ");
    case "proposal_created":
      return `${d.number} · ${fmtEUR(Number(d.total ?? 0), true)}`;
    case "proposal_sent":
    case "proposal_accepted":
    case "proposal_rejected":
    case "proposal_reopened":
      return `${d.number} · ${fmtEUR(Number(d.total ?? 0), true)}${d.note ? ` · ${d.note}` : ""}`;
    case "document_added":
    case "document_deleted":
      return String(d.filename ?? "");
    case "agent_qualified":
      return `agente ${d.agent}${d.lead_score != null ? ` · pontuação ${d.lead_score}` : ""}`;
    case "agent_scored":
      return `agente ${d.agent}: ${d.from ?? "—"} → ${d.to}${d.reason ? ` · ${d.reason}` : ""}`;
    case "agent_assigned":
      return `agente ${d.agent} → ${d.to_name ?? "—"}`;
    case "meeting_requested":
      return `agente ${d.agent} · tarefa criada para o comercial confirmar`;
    case "agent_paused":
    case "agent_resumed":
      return "";
    default:
      return "";
  }
}

function TouchCard({ title, t }: { title: string; t: Touch }) {
  return (
    <div className="rounded-lg surface-2 p-2 text-xs">
      <div className="font-medium">{title}</div>
      <div>{label(SOURCE_LABELS, t.source)}{t.utm_medium ? ` · ${t.utm_medium}` : ""}{t.utm_campaign ? ` · ${t.utm_campaign}` : ""}</div>
      {t.landing_page && <div className="truncate text-muted" title={t.landing_page}>Página: {t.landing_page}</div>}
      {t.referrer && <div className="truncate text-muted" title={t.referrer}>Referência: {t.referrer}</div>}
      {t.at && <div className="text-muted">{fmtDateTime(t.at)}</div>}
    </div>
  );
}

interface AgentState {
  paused: boolean;
  conversations: { agent: string; conversation_id: string; paused: boolean; paused_by_name: string | null; paused_at: string | null }[];
}

/** Assumir a conversa: o agente (Rafael) deixa de responder e de mover/atribuir este contacto. */
function AgentControl({ contactId }: { contactId: string }) {
  const { canWrite } = useSession();
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["contact-agent", contactId], queryFn: () => api<AgentState>(`/contacts/${contactId}/agent`) });
  const toggle = useMutation({
    mutationFn: (paused: boolean) => api<AgentState>(`/contacts/${contactId}/agent`, { method: "POST", body: { paused } }),
    onSuccess: (r) => {
      qc.setQueryData(["contact-agent", contactId], r);
      qc.invalidateQueries({ queryKey: ["contact", contactId] });
      toast.success(r.paused ? "Conversa assumida: o agente fica em pausa para este contacto." : "Agente retomado para este contacto.");
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Erro"),
  });
  if (!data) return null;
  return (
    <div className="mb-4 rounded-xl border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Bot className="h-4 w-4" />
        <span className="text-sm font-medium">Agente IA (Rafael)</span>
        <Badge className={data.paused ? "bg-amber-500/15 text-amber-700" : "bg-emerald-500/15 text-emerald-700"}>
          {data.paused ? "Em pausa — comercial assumiu" : "Ativo"}
        </Badge>
        {canWrite && (
          <Button size="sm" variant="outline" className="ml-auto" loading={toggle.isPending} onClick={() => toggle.mutate(!data.paused)}>
            {data.paused ? <><Play className="h-4 w-4" /> Retomar agente</> : <><Hand className="h-4 w-4" /> Assumir conversa</>}
          </Button>
        )}
      </div>
      <p className="mt-1 text-xs text-muted">
        Com o agente em pausa, a API do Rafael indica <code>agent_paused</code> e recusa mover ou atribuir este contacto. O Rafael deve consultar este estado antes de responder.
      </p>
      {data.conversations.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs text-muted">
          {data.conversations.map((cv) => (
            <li key={`${cv.agent}-${cv.conversation_id}`}>
              {cv.agent} · {cv.conversation_id.startsWith("contact:") ? "registo do CRM" : cv.conversation_id} · {cv.paused ? `em pausa${cv.paused_by_name ? ` (${cv.paused_by_name}` : ""}${cv.paused_at ? `, ${fmtDateTime(cv.paused_at)})` : cv.paused_by_name ? ")" : ""}` : "ativa"}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function OpportunityEditor({ o, onSaved }: { o: Opportunity & { stage_name: string }; onSaved: () => void }) {
  const { canWrite } = useSession();
  const { data: facets } = useFacets();
  const { data: allFields } = useCustomFields("opportunity");
  const fields = (allFields ?? []).filter((f) => !f.pipeline_id || f.pipeline_id === o.pipeline_id);
  const [custom, setCustom] = useState<CustomValues>(o.custom ?? {});
  const [errors, setErrors] = useState<Record<string, string>>();
  const [f, setF] = useState({
    title: o.title,
    value: String(o.value),
    owner_id: o.owner_id ?? "",
    priority: o.priority,
    lead_score: o.lead_score?.toString() ?? "",
    next_action: o.next_action ?? "",
    next_action_at: toLocalInput(o.next_action_at),
    expected_close_date: o.expected_close_date ?? "",
    tags: o.tags.join(", "),
  });
  const [note, setNote] = useState("");
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      api(`/opportunities/${o.id}`, {
        method: "PATCH",
        body: {
          version: o.version,
          title: f.title,
          value: Number(f.value || 0),
          ...(f.owner_id ? { owner_id: f.owner_id } : { clear_owner: true }),
          priority: f.priority,
          lead_score: f.lead_score === "" ? null : Number(f.lead_score),
          next_action: f.next_action || null,
          next_action_at: f.next_action_at ? new Date(f.next_action_at).toISOString() : null,
          expected_close_date: f.expected_close_date || null,
          tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean),
          custom: editableValues(fields, custom),
        },
      }),
    onSuccess: () => {
      setErrors(undefined);
      toast.success("Oportunidade atualizada.");
      qc.invalidateQueries({ queryKey: ["board"] });
      onSaved();
    },
    onError: (e: ApiError) => {
      toast.error(e.message);
      setErrors(fieldErrors(e.detail));
      if (e.status === 409) onSaved();
    },
  });
  const addNote = useMutation({
    mutationFn: () => api(`/opportunities/${o.id}/notes`, { method: "POST", body: { text: note } }),
    onSuccess: () => {
      setNote("");
      toast.success("Nota adicionada.");
      onSaved();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div className="space-y-3 rounded-xl border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge>{o.stage_name}</Badge>
        <Badge className={o.status === "won" ? "bg-green-100 text-green-700" : o.status === "lost" ? "bg-red-100 text-red-700" : ""}>
          {o.status === "open" ? "Em aberto" : o.status === "won" ? "Ganho" : "Perdido"}
        </Badge>
        {o.lost_reason && <span className="text-xs text-muted">Motivo: {o.lost_reason}</span>}
        <span className="ml-auto text-xs text-muted">Criada a {fmtDate(o.created_at)}</span>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Título" className="sm:col-span-2"><Input value={f.title} disabled={!canWrite} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Valor da oportunidade (€)"><Input type="number" min={0} value={f.value} disabled={!canWrite} onChange={(e) => setF({ ...f, value: e.target.value })} /></Field>
        <Field label="Responsável">
          <Select value={f.owner_id} disabled={!canWrite} onChange={(e) => setF({ ...f, owner_id: e.target.value })}>
            <option value="">Sem responsável</option>
            {facets?.owners.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </Select>
        </Field>
        <Field label="Prioridade">
          <Select value={f.priority} disabled={!canWrite} onChange={(e) => setF({ ...f, priority: e.target.value as Opportunity["priority"] })}>
            <option value="baixa">Baixa</option>
            <option value="media">Média</option>
            <option value="alta">Alta</option>
          </Select>
        </Field>
        <Field label="Lead Scoring (0-100)"><Input type="number" min={0} max={100} value={f.lead_score} disabled={!canWrite} onChange={(e) => setF({ ...f, lead_score: e.target.value })} /></Field>
        <Field label="Próxima ação"><Input value={f.next_action} disabled={!canWrite} onChange={(e) => setF({ ...f, next_action: e.target.value })} /></Field>
        <Field label="Data da próxima ação"><Input type="datetime-local" value={f.next_action_at} disabled={!canWrite} onChange={(e) => setF({ ...f, next_action_at: e.target.value })} /></Field>
        <Field label="Data prevista de fecho"><Input type="date" value={f.expected_close_date} disabled={!canWrite} onChange={(e) => setF({ ...f, expected_close_date: e.target.value })} /></Field>
        <Field label="Tags (separadas por vírgulas)"><Input value={f.tags} disabled={!canWrite} onChange={(e) => setF({ ...f, tags: e.target.value })} /></Field>
      </div>
      {fields.length > 0 && (
        <div className="border-t pt-3">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Campos personalizados</div>
          <CustomFieldsForm fields={fields} values={custom} errors={errors} disabled={!canWrite} docTarget={{ opportunity_id: o.id, contact_id: o.contact_id }} onChange={(k, v) => setCustom({ ...custom, [k]: v })} />
        </div>
      )}
      {canWrite && (
        <div className="flex justify-end">
          <Button size="sm" loading={save.isPending} onClick={() => save.mutate()}><Save className="h-4 w-4" /> Guardar oportunidade</Button>
        </div>
      )}
      {canWrite && (
        <div className="flex gap-2 border-t pt-3">
          <Textarea rows={2} placeholder="Adicionar nota interna…" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" variant="outline" disabled={!note.trim()} loading={addNote.isPending} onClick={() => addNote.mutate()}>Adicionar</Button>
        </div>
      )}
    </div>
  );
}

export function ContactDrawer({ contactId, onClose }: { contactId: string | null; onClose: () => void }) {
  const { canWrite, hasModule, isAdmin } = useSession();
  const qc = useQueryClient();
  const [tab, setTab] = useState<TabKey>("geral");
  const { data, isLoading, refetch } = useQuery({
    queryKey: ["contact", contactId],
    queryFn: () => api<Ficha>(`/contacts/${contactId}`),
    enabled: !!contactId,
  });
  const [form, setForm] = useState<Partial<Contact>>({});
  const [custom, setCustom] = useState<CustomValues>({});
  const [errors, setErrors] = useState<Record<string, string>>();
  useEffect(() => {
    if (data) {
      setForm(data.contact);
      setCustom(data.contact.custom ?? {});
      setErrors(undefined);
    }
  }, [data]);
  const { data: companies } = useQuery({
    queryKey: ["company-names", contactId],
    queryFn: () => api<Paged<Company>>("/companies", { query: { page_size: 200 } }),
    enabled: !!contactId && canWrite,
    staleTime: 60_000,
  });
  useEffect(() => setTab("geral"), [contactId]);

  const save = useMutation({
    mutationFn: () => {
      const keys = ["first_name", "last_name", "email", "phone", "whatsapp", "company_name", "nif", "website", "location", "postal_code", "sector", "notes"] as const;
      const body: Record<string, unknown> = {};
      for (const k of keys) body[k] = (form[k] as string | null) || null;
      body.first_name = form.first_name ?? "";
      body.last_name = form.last_name ?? "";
      body.tags = form.tags ?? [];
      body.custom = editableValues(data?.fields ?? [], custom);
      return api(`/contacts/${contactId}`, { method: "PATCH", body });
    },
    onSuccess: () => {
      setErrors(undefined);
      toast.success("Contacto guardado.");
      refetch();
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (e: ApiError) => {
      toast.error(e.message);
      setErrors(fieldErrors(e.detail));
    },
  });
  const consent = useMutation({
    mutationFn: (value: boolean) => api(`/contacts/${contactId}`, { method: "PATCH", body: { consent_marketing: value } }),
    onSuccess: () => refetch(),
  });

  const c = data?.contact;
  const firstLead = data?.leads[data.leads.length - 1];
  const lastLead = data?.leads[0];
  const qualification = data?.leads.find((l) => Object.keys(l.qualification).length)?.qualification;

  const input = (k: keyof Contact, lbl: string, type = "text") => (
    <Field label={lbl}>
      <Input type={type} value={(form[k] as string) ?? ""} disabled={!canWrite} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
    </Field>
  );

  return (
    <Drawer open={!!contactId} onOpenChange={(o) => !o && onClose()} title="Ficha do contacto">
      {isLoading || !data || !c ? (
        <div className="flex flex-1 items-center justify-center"><Spinner /></div>
      ) : (
        <>
          <div className="border-b px-5 pb-0 pt-5">
            <div className="flex items-center gap-3 pr-8">
              <Avatar name={c.full_name} className="h-12 w-12 text-base" />
              <div className="min-w-0">
                <h2 className="truncate text-lg font-semibold">{c.full_name}</h2>
                <div className="flex flex-wrap gap-x-3 text-sm text-muted">
                  {c.company_name && <span>{c.company_name}</span>}
                  {c.email && <a href={`mailto:${c.email}`} className="flex items-center gap-1 hover:text-brand"><Mail className="h-3.5 w-3.5" />{c.email}</a>}
                  {c.phone && <a href={`tel:${c.phone}`} className="flex items-center gap-1 hover:text-brand"><Phone className="h-3.5 w-3.5" />{c.phone}</a>}
                </div>
              </div>
              {c.is_demo && <Badge className="ml-auto bg-brand/15 text-brand-600">DEMO</Badge>}
            </div>
            <div className="mt-4">
              <Tabs<TabKey>
                value={tab}
                onChange={setTab}
                tabs={([
                  { key: "geral", label: "Informação Geral" },
                  { key: "historico", label: "Histórico", count: data.history.length },
                  { key: "conversas", label: "Conversas", module: "comunicacoes" },
                  { key: "oportunidades", label: "Oportunidades", count: data.opportunities.length },
                  { key: "tarefas", label: "Tarefas", module: "tarefas" },
                  { key: "reunioes", label: "Reuniões", module: "tarefas" },
                  { key: "documentos", label: "Documentos" },
                  { key: "propostas", label: "Propostas", module: "propostas" },
                  { key: "vendas", label: "Vendas", count: data.opportunities.filter((o) => o.status === "won").length },
                  { key: "ia", label: "Inteligência Artificial" },
                  { key: "origem", label: "Origem e Atribuição", count: data.leads.length },
                  { key: "consentimentos", label: "Consentimentos" },
                ] as { key: TabKey; label: string; count?: number; module?: string }[]).filter((t) => hasModule(t.module))}
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto p-5">
            {tab === "geral" && (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  {input("first_name", "Nome")}
                  {input("last_name", "Apelido")}
                  {input("email", "Email", "email")}
                  {input("phone", "Telefone")}
                  {input("whatsapp", "WhatsApp")}
                  <Field label="Empresa" hint="Escolha uma empresa existente ou escreva um nome novo para a criar.">
                    <Input list="dx-company-names" value={form.company_name ?? ""} disabled={!canWrite} onChange={(e) => setForm({ ...form, company_name: e.target.value })} />
                    <datalist id="dx-company-names">
                      {companies?.items.map((co) => <option key={co.id} value={co.name} />)}
                    </datalist>
                  </Field>
                  {input("nif", "NIF")}
                  {input("website", "Website")}
                  {input("location", "Localização")}
                  {input("postal_code", "Código postal")}
                  {input("sector", "Setor de atividade")}
                  <Field label="Tags (separadas por vírgulas)">
                    <Input value={(form.tags ?? []).join(", ")} disabled={!canWrite} onChange={(e) => setForm({ ...form, tags: e.target.value.split(",").map((t) => t.trim()).filter(Boolean) })} />
                  </Field>
                </div>
                {data.fields.some((f) => !f.hidden) && (
                  <div className="border-t pt-3">
                    <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Campos personalizados</div>
                    <CustomFieldsForm fields={data.fields} values={custom} errors={errors} disabled={!canWrite} docTarget={{ contact_id: c.id }} onChange={(k, v) => setCustom({ ...custom, [k]: v })} />
                  </div>
                )}
                <Field label="Notas internas"><Textarea rows={4} value={form.notes ?? ""} disabled={!canWrite} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
                <div className="text-xs text-muted">Data de entrada: {fmtDateTime(c.created_at)} · Primeira origem: {label(SOURCE_LABELS, c.first_source)} · Última origem: {label(SOURCE_LABELS, c.last_source)}</div>
                {canWrite && <div className="flex justify-end"><Button loading={save.isPending} onClick={() => save.mutate()}><Save className="h-4 w-4" /> Guardar contacto</Button></div>}
              </div>
            )}
            {tab === "oportunidades" && (
              <div className="space-y-3">
                {data.opportunities.length === 0 && <Empty title="Sem oportunidades" />}
                {data.opportunities.map((o) => <OpportunityEditor key={`${o.id}-${o.version}`} o={o} onSaved={() => refetch()} />)}
              </div>
            )}
            {(tab === "tarefas" || tab === "reunioes") && (
              <ContactAgenda
                kind={tab === "tarefas" ? "tasks" : "meetings"}
                contactId={c.id}
                contactName={c.full_name}
                opportunityId={data.opportunities.find((o) => o.status === "open")?.id ?? null}
              />
            )}
            {PLANNED_TABS[tab] && (
              <Empty title={`${PLANNED_TABS[tab]!.title} — disponível na Fase ${PLANNED_TABS[tab]!.phase}`} icon={PLANNED_TABS[tab]!.icon}>
                Este separador fica ligado aos registos deste contacto quando o módulo for disponibilizado (ver plano de fases).
              </Empty>
            )}
            {tab === "conversas" && <ContactConversations contactId={c.id} />}
            {tab === "documentos" && (
              <DocumentsPanel target={{ contact_id: c.id }} query={{ contact_id: c.id }} opportunities={data.opportunities.map((o) => ({ id: o.id, title: o.title }))} />
            )}
            {tab === "propostas" && (
              <ContactProposals contactId={c.id} opportunities={data.opportunities.map((o) => ({ id: o.id, title: o.title, status: o.status }))} />
            )}
            {tab === "vendas" && (() => {
              const won = data.opportunities.filter((o) => o.status === "won");
              return won.length === 0 ? (
                <Empty title="Sem vendas registadas" icon={<Trophy className="h-8 w-8" />}>As oportunidades ganhas deste contacto aparecem aqui.</Empty>
              ) : (
                <div className="overflow-hidden rounded-xl border">
                  <table className="w-full text-sm">
                    <thead className="surface-2 text-left text-xs text-muted">
                      <tr><th className="px-3 py-2">Oportunidade</th><th className="px-3 py-2">Fechada em</th><th className="px-3 py-2">Origem</th><th className="px-3 py-2 text-right">Valor</th></tr>
                    </thead>
                    <tbody>
                      {won.map((o) => (
                        <tr key={o.id} className="border-t">
                          <td className="px-3 py-2">{o.title}</td>
                          <td className="px-3 py-2">{fmtDate(o.closed_at)}</td>
                          <td className="px-3 py-2">{label(SOURCE_LABELS, o.source)}{o.campaign ? ` · ${o.campaign}` : ""}</td>
                          <td className="px-3 py-2 text-right font-medium">{fmtEUR(o.value)}</td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot><tr className="border-t font-semibold"><td className="px-3 py-2" colSpan={3}>Total</td><td className="px-3 py-2 text-right">{fmtEUR(won.reduce((a, o) => a + o.value, 0))}</td></tr></tfoot>
                  </table>
                </div>
              );
            })()}
            {tab === "historico" && (
              <ol className="relative space-y-4 border-l pl-5">
                {data.history.map((h) => (
                  <li key={h.id}>
                    <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-brand" />
                    <div className="text-sm font-medium">{HISTORY_LABEL[h.type] ?? h.type}</div>
                    <div className="text-sm text-muted">{describe(h)}</div>
                    <div className="text-xs text-muted">{fmtDateTime(h.created_at)}{h.user_name ? ` · ${h.user_name}` : ""}</div>
                  </li>
                ))}
                {data.history.length === 0 && <Empty title="Sem histórico" />}
              </ol>
            )}
            {tab === "origem" && (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border p-3">
                    <div className="text-xs text-muted">Primeira origem</div>
                    <div className="font-medium">{label(SOURCE_LABELS, firstLead?.source)}</div>
                    <div className="text-xs text-muted">{fmtDateTime(firstLead?.received_at)}</div>
                  </div>
                  <div className="rounded-xl border p-3">
                    <div className="text-xs text-muted">Última origem</div>
                    <div className="font-medium">{label(SOURCE_LABELS, lastLead?.source)}</div>
                    <div className="text-xs text-muted">{fmtDateTime(lastLead?.received_at)}</div>
                  </div>
                </div>
                {data.leads.map((l) => (
                  <div key={l.id} className="rounded-xl border p-3 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className={LEAD_STATUS[l.status]?.cls}>{LEAD_STATUS[l.status]?.label}</Badge>
                      <b>{label(SOURCE_LABELS, l.source)}</b>
                      <span className="text-muted">via {label(CHANNEL_LABELS, l.channel)}</span>
                      {l.agent && <Badge><Bot className="h-3 w-3" /> {l.agent}</Badge>}
                      <span className="ml-auto text-xs text-muted">{fmtDateTime(l.received_at)}</span>
                    </div>
                    {l.campaign && <div className="mt-1 text-muted">Campanha: {l.campaign}</div>}
                    {l.form_name && <div className="text-muted">Formulário: {l.form_name}</div>}
                    {l.message && <div className="mt-1 rounded-lg surface-2 p-2">{l.message}</div>}
                    {Object.entries(l.attribution).some(([, v]) => typeof v === "string") && (
                      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
                        {Object.entries(l.attribution).filter(([, v]) => typeof v === "string").map(([k, v]) => (
                          <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="truncate">{v as string}</dd></div>
                        ))}
                      </dl>
                    )}
                    {(l.attribution.first_touch || l.attribution.last_touch) && (
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        {l.attribution.first_touch && <TouchCard title="Primeira visita (tracking DX)" t={l.attribution.first_touch} />}
                        {l.attribution.last_touch && <TouchCard title="Última visita (tracking DX)" t={l.attribution.last_touch} />}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
            {tab === "ia" && hasModule("ia") && <div className="mb-4"><ContactAi contactId={c.id} /></div>}
            {tab === "ia" && hasModule("agentes") && <AgentControl contactId={c.id} />}
            {tab === "ia" && (
              qualification ? (
                <dl className="grid gap-2 sm:grid-cols-2">
                  {Object.entries(qualification).filter(([k]) => k !== "conversation_history").map(([k, v]) => (
                    <div key={k} className="rounded-xl border p-3">
                      <dt className="text-xs text-muted">{k}</dt>
                      <dd className="text-sm">{typeof v === "boolean" ? (v ? "Sim" : "Não") : Array.isArray(v) ? v.join(", ") : String(v)}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <Empty title="Sem qualificação por IA" icon={<Bot className="h-8 w-8" />}>
                  Quando o Rafael ou outro agente qualificar este contacto, os dados aparecem aqui.
                </Empty>
              )
            )}
            {tab === "consentimentos" && (
              <div className="space-y-3">
                <div className="rounded-xl border p-4">
                  <div className="text-sm font-medium">Consentimento de marketing</div>
                  <div className="mt-1 text-sm text-muted">
                    Estado: <b>{c.consent_marketing === null ? "Não registado" : c.consent_marketing ? "Concedido" : "Recusado"}</b>
                    {c.consent_at && ` · registado a ${fmtDateTime(c.consent_at)}`}
                  </div>
                  {canWrite && (
                    <div className="mt-3 flex gap-2">
                      <Button size="sm" variant="outline" onClick={() => consent.mutate(true)} disabled={c.consent_marketing === true}>Registar concedido</Button>
                      <Button size="sm" variant="outline" onClick={() => consent.mutate(false)} disabled={c.consent_marketing === false}>Registar recusa / retirada</Button>
                    </div>
                  )}
                </div>
                {isAdmin ? <GdprPanel contactId={c.id} anonymizedAt={c.anonymized_at} />
                  : <p className="text-xs text-muted">Pedidos de acesso ou eliminação de dados pessoais (RGPD) são tratados por um administrador.</p>}
              </div>
            )}
          </div>
        </>
      )}
      {data && data.opportunities.length > 0 && tab !== "oportunidades" && (
        <div className="border-t px-5 py-3 text-sm text-muted">
          {data.opportunities.length} oportunidade(s) · valor total {fmtEUR(data.opportunities.reduce((a, o) => a + o.value, 0))}
        </div>
      )}
    </Drawer>
  );
}
