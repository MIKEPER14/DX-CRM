import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowLeft, Bot, CheckCheck, Check, Clock, ExternalLink, FileText, Inbox as InboxIcon, Lock, Paperclip,
  Search, Send, StickyNote, UserCheck, X, Zap,
} from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { ChannelIcon, CONV_STATUS, KIND_META, MSG_STATUS, PATH_TO_KIND } from "@/components/inbox/shared";
import { api, ApiError, apiUpload } from "@/lib/api";
import { fmtDateTime, fmtEUR, label, SOURCE_LABELS } from "@/lib/format";
import { useFacets } from "@/lib/hooks";
import type { ConversationDetail, ConversationRow, InboxAttachment, InboxCounts, InboxMessage, InboxTemplate, QuickReply } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

type Filter = "all" | "me" | "none" | "unread";

function shortTime(iso: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  const today = new Date();
  if (d.toDateString() === today.toDateString())
    return d.toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Lisbon" });
  return d.toLocaleDateString("pt-PT", { day: "2-digit", month: "2-digit", timeZone: "Europe/Lisbon" });
}

// ---------------------------------------------------------------- Lista (painel esquerdo)

function ConversationList({ kind, selected, onSelect }: { kind?: string; selected: string | null; onSelect: (id: string) => void }) {
  const { tenantId } = useSession();
  const [filter, setFilter] = useState<Filter>("all");
  const [status, setStatus] = useState("open");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSearch(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const { data: counts } = useQuery({ queryKey: ["inbox-counts", tenantId], queryFn: () => api<InboxCounts>("/inbox/counts"), refetchInterval: 15000 });
  const { data, isLoading } = useQuery({
    queryKey: ["inbox", tenantId, kind, filter, status, search],
    queryFn: () =>
      api<{ total: number; items: ConversationRow[] }>("/inbox/conversations", {
        query: {
          kind,
          status: status || undefined,
          assigned: filter === "me" || filter === "none" ? filter : undefined,
          unread: filter === "unread" || undefined,
          q: search || undefined,
          limit: 100,
        },
      }),
    refetchInterval: 10000,
  });
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="space-y-2 border-b p-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted" />
          <Input className="pl-8" placeholder="Pesquisar nome, email, telefone ou texto…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Pesquisar conversas" />
        </div>
        <div className="flex flex-wrap gap-1">
          {([
            ["all", "Todas"],
            ["me", `Minhas${counts ? ` (${counts.mine})` : ""}`],
            ["none", `Sem responsável${counts ? ` (${counts.unassigned})` : ""}`],
            ["unread", "Por ler"],
          ] as [Filter, string][]).map(([k, l]) => (
            <button key={k} onClick={() => setFilter(k)}
              className={cn("rounded-full border px-2.5 py-0.5 text-xs", filter === k ? "border-brand bg-brand text-white" : "hover:border-brand")}>
              {l}
            </button>
          ))}
        </div>
        <Select className="h-8 text-xs" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
          <option value="open">Abertas</option>
          <option value="pending">Pendentes</option>
          <option value="closed">Fechadas</option>
          <option value="">Todos os estados</option>
        </Select>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto scroll-thin">
        {isLoading ? <div className="p-4"><Spinner /></div> : !data?.items.length ? (
          <Empty title="Sem conversas" icon={<InboxIcon className="h-8 w-8" />}>
            As mensagens recebidas nos canais configurados aparecem aqui.
          </Empty>
        ) : (
          data.items.map((c) => (
            <button key={c.id} onClick={() => onSelect(c.id)}
              className={cn("flex w-full items-start gap-2 border-b px-3 py-2.5 text-left hover:bg-black/5 dark:hover:bg-white/5", selected === c.id && "bg-brand/10")}>
              <ChannelIcon kind={c.channel?.kind} className="mt-0.5" />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1">
                  <span className={cn("truncate text-sm", c.unread_count > 0 ? "font-semibold" : "font-medium")}>{c.display_name}</span>
                  {c.handled_by === "agent" && <Bot className="h-3.5 w-3.5 shrink-0 text-violet-600" aria-label="Com o agente virtual" />}
                  <span className="ml-auto shrink-0 text-[11px] text-muted">{shortTime(c.last_message_at)}</span>
                </div>
                <div className="flex items-center gap-1">
                  <span className="truncate text-xs text-muted">{c.subject ? `${c.subject} · ` : ""}{c.last_preview ?? "—"}</span>
                  {c.unread_count > 0 && (
                    <span className="ml-auto shrink-0 rounded-full bg-brand px-1.5 text-[10px] font-semibold text-white">{c.unread_count}</span>
                  )}
                </div>
                <div className="mt-0.5 flex items-center gap-1 text-[11px] text-muted">
                  {c.assigned_user_name ? <span className="truncate">{c.assigned_user_name}</span> : <span>Sem responsável</span>}
                  {c.is_demo && <Badge className="ml-auto bg-brand/15 px-1 text-[10px] text-brand-600">DEMO</Badge>}
                </div>
              </div>
            </button>
          ))
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Conversa (painel central)

function StatusTick({ m }: { m: InboxMessage }) {
  const t = label(MSG_STATUS, m.status);
  if (m.status === "read") return <CheckCheck className="h-3.5 w-3.5 text-sky-500" aria-label={t} />;
  if (m.status === "delivered") return <CheckCheck className="h-3.5 w-3.5" aria-label={t} />;
  if (m.status === "sent") return <Check className="h-3.5 w-3.5" aria-label={t} />;
  if (m.status === "failed") return <AlertTriangle className="h-3.5 w-3.5 text-red-300" aria-label={t} />;
  if (m.status === "test") return <Clock className="h-3.5 w-3.5" aria-label={t} />;
  return null;
}

function Attachments({ items }: { items: InboxAttachment[] }) {
  if (!items.length) return null;
  return (
    <div className="mt-1 space-y-1">
      {items.map((a, i) =>
        a.document_id ? (
          <a key={i} href={`/api/v1/documents/${a.document_id}/download`} target="_blank" rel="noreferrer"
            className="flex items-center gap-1 text-xs underline">
            <Paperclip className="h-3 w-3" /> {a.filename}
          </a>
        ) : (
          <div key={i} className="flex items-center gap-1 text-xs opacity-80"><Paperclip className="h-3 w-3" /> {a.filename}{a.note ? ` — ${a.note}` : ""}</div>
        ),
      )}
    </div>
  );
}

function Bubble({ m }: { m: InboxMessage }) {
  if (m.sender === "system" || (m.direction === "note" && m.sender === "agent")) {
    return <div className="my-2 text-center text-xs text-muted">{m.body} · {fmtDateTime(m.created_at)}</div>;
  }
  if (m.direction === "note") {
    return (
      <div className="my-2 ml-auto max-w-[80%] rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">
        <div className="mb-0.5 flex items-center gap-1 text-[11px] font-semibold"><StickyNote className="h-3 w-3" /> Nota interna · {m.user_name ?? "—"}</div>
        <div className="whitespace-pre-wrap break-words">{m.body}</div>
        <div className="mt-1 text-right text-[10px] opacity-70">{fmtDateTime(m.created_at)}</div>
      </div>
    );
  }
  const out = m.direction === "out";
  return (
    <div className={cn("my-1.5 flex", out ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[80%] rounded-2xl px-3 py-2 text-sm", out ? "bg-brand text-white" : "surface border")}>
        {out && (
          <div className="mb-0.5 text-[11px] font-semibold opacity-80">
            {m.sender === "agent" ? "Agente virtual" : m.sender === "automation" ? "Automação" : m.user_name ?? "Equipa"}
          </div>
        )}
        {m.template && (
          <div className="mb-1 flex items-center gap-1 text-[11px] font-semibold opacity-90"><FileText className="h-3 w-3" /> Modelo «{m.template.name}»{m.template.params.length ? `: ${m.template.params.join(" · ")}` : ""}</div>
        )}
        {m.body && <div className="whitespace-pre-wrap break-words">{m.body}</div>}
        <Attachments items={m.attachments} />
        <div className={cn("mt-1 flex items-center justify-end gap-1 text-[10px]", out ? "text-white/80" : "text-muted")}>
          {fmtDateTime(m.created_at)}
          {out && <StatusTick m={m} />}
          {out && m.status === "test" && <span>· teste</span>}
        </div>
        {m.error && m.status === "failed" && <div className="mt-1 rounded bg-black/20 px-1.5 py-0.5 text-[11px]">{m.error}</div>}
      </div>
    </div>
  );
}

function TemplateDialog({ open, onOpenChange, templates, onSend, sending }: {
  open: boolean; onOpenChange: (o: boolean) => void; templates: InboxTemplate[]; sending: boolean;
  onSend: (t: { name: string; language: string; params: string[] }) => void;
}) {
  const usable = templates.filter((t) => t.status === "APPROVED");
  const [name, setName] = useState("");
  const [params, setParams] = useState<string[]>([]);
  const tpl = usable.find((t) => `${t.name}|${t.language}` === name);
  useEffect(() => {
    if (open) {
      setName(usable[0] ? `${usable[0].name}|${usable[0].language}` : "");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  useEffect(() => {
    setParams(Array.from({ length: tpl?.params ?? 0 }, () => ""));
  }, [tpl?.name, tpl?.language, tpl?.params]);
  let preview = tpl?.text ?? "";
  params.forEach((p, i) => (preview = preview.split(`{{${i + 1}}}`).join(p || `{{${i + 1}}}`)));
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Enviar modelo do WhatsApp"
      description="Fora da janela de 24 h, o WhatsApp só permite modelos aprovados pela Meta. Os modelos de marketing exigem consentimento do contacto."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
        <Button loading={sending} disabled={!tpl || params.some((p) => !p.trim())} onClick={() => tpl && onSend({ name: tpl.name, language: tpl.language, params })}>Enviar modelo</Button></>}>
      {!usable.length ? (
        <Empty title="Sem modelos aprovados">Sincronize os modelos na página Canais (administrador).</Empty>
      ) : (
        <div className="space-y-3">
          <Field label="Modelo">
            <Select value={name} onChange={(e) => setName(e.target.value)}>
              {usable.map((t) => <option key={`${t.name}|${t.language}`} value={`${t.name}|${t.language}`}>{t.name} ({t.language}) · {t.category === "MARKETING" ? "Marketing" : t.category === "UTILITY" ? "Utilidade" : t.category ?? "—"}</option>)}
            </Select>
          </Field>
          {params.map((p, i) => (
            <Field key={i} label={`Variável {{${i + 1}}}`}>
              <Input value={p} onChange={(e) => setParams(params.map((x, j) => (j === i ? e.target.value : x)))} />
            </Field>
          ))}
          {preview && <div className="whitespace-pre-wrap rounded-lg surface-2 p-3 text-sm">{preview}</div>}
        </div>
      )}
    </Dialog>
  );
}

function Composer({ conv, onSent }: { conv: ConversationDetail; onSent: () => void }) {
  const { tenantId } = useSession();
  const [mode, setMode] = useState<"message" | "note">("message");
  const [text, setText] = useState("");
  const [files, setFiles] = useState<{ document_id: string; filename: string }[]>([]);
  const [tplOpen, setTplOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    setText("");
    setFiles([]);
    setMode("message");
  }, [conv.id]);
  const { data: quick } = useQuery({ queryKey: ["quick-replies", tenantId], queryFn: () => api<QuickReply[]>("/inbox/quick-replies") });
  const send = useMutation({
    mutationFn: (body: Record<string, unknown>) => api(`/inbox/conversations/${conv.id}/messages`, { method: "POST", body }),
    onSuccess: (_d, body) => {
      setText("");
      setFiles([]);
      setTplOpen(false);
      if (body.kind === "note") toast.success("Nota interna adicionada.");
      onSent();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const w = conv.window;
  const canFree = w.free_text && !conv.opted_out;
  const slash = text.startsWith("/") ? text.slice(1).toLowerCase() : null;
  const matches = slash !== null && quick ? quick.filter((q) => q.shortcut.startsWith(slash)).slice(0, 6) : [];
  async function upload(f: File) {
    const fd = new FormData();
    fd.append("conversation_id", conv.id);
    fd.append("file", f);
    setUploading(true);
    try {
      const r = await apiUpload<{ document_id: string; filename: string }>("/inbox/attachments", fd);
      setFiles((x) => [...x, r]);
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally {
      setUploading(false);
    }
  }
  const submit = () => {
    if (mode === "note") return send.mutate({ kind: "note", body: text });
    send.mutate({ body: text, attachment_ids: files.map((f) => f.document_id) });
  };
  return (
    <div className="border-t p-3">
      <div className="mb-2 flex items-center gap-2">
        <Tabs<"message" | "note"> value={mode} onChange={setMode} tabs={[{ key: "message", label: "Responder" }, { key: "note", label: "Nota interna" }]} />
        {conv.channel?.kind === "whatsapp" && mode === "message" && (
          <Button size="sm" variant="outline" className="ml-auto" onClick={() => setTplOpen(true)} disabled={conv.opted_out}><FileText className="h-3.5 w-3.5" /> Modelo</Button>
        )}
      </div>
      {mode === "message" && !canFree && w.reason && (
        <div className="mb-2 flex items-start gap-2 rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-300">
          <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {w.reason}
        </div>
      )}
      {mode === "message" && canFree && w.tag && (
        <div className="mb-2 rounded-lg bg-sky-500/10 px-3 py-2 text-xs text-sky-800 dark:text-sky-300">{w.reason}</div>
      )}
      {matches.length > 0 && (
        <div className="mb-2 overflow-hidden rounded-lg border">
          {matches.map((q) => (
            <button key={q.id} className="block w-full px-3 py-1.5 text-left text-sm hover:bg-black/5 dark:hover:bg-white/5" onClick={() => setText(q.body)}>
              <span className="font-mono text-xs text-brand">/{q.shortcut}</span> {q.title}
            </button>
          ))}
        </div>
      )}
      {files.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-1">
          {files.map((f) => (
            <span key={f.document_id} className="flex items-center gap-1 rounded-full surface-2 px-2 py-0.5 text-xs">
              <Paperclip className="h-3 w-3" /> {f.filename}
              <button aria-label={`Remover ${f.filename}`} onClick={() => setFiles(files.filter((x) => x.document_id !== f.document_id))}><X className="h-3 w-3" /></button>
            </span>
          ))}
        </div>
      )}
      <div className="flex items-end gap-2">
        <Textarea
          rows={2}
          className={cn("flex-1 resize-none", mode === "note" && "border-amber-300 bg-amber-50/60 dark:bg-amber-950/30")}
          placeholder={mode === "note" ? "Nota visível só para a equipa…" : canFree ? "Escreva a resposta… (use / para respostas rápidas)" : "Envio de texto livre indisponível"}
          value={text}
          disabled={mode === "message" && !canFree}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && (text.trim() || files.length)) {
              e.preventDefault();
              submit();
            }
          }}
          aria-label={mode === "note" ? "Nota interna" : "Mensagem"}
        />
        <div className="flex flex-col gap-1">
          {mode === "message" && quick && quick.length > 0 && (
            <Select className="h-8 w-10 px-1 text-xs" value="" onChange={(e) => { const q = quick.find((x) => x.id === e.target.value); if (q) setText(q.body); }} aria-label="Respostas rápidas" title="Respostas rápidas" disabled={!canFree}>
              <option value="">⚡</option>
              {quick.map((q) => <option key={q.id} value={q.id}>/{q.shortcut} — {q.title}</option>)}
            </Select>
          )}
          {mode === "message" && conv.attachments_supported && (
            <>
              <input ref={fileRef} type="file" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
              <Button size="icon" variant="ghost" className="h-8 w-9" loading={uploading} disabled={!canFree} onClick={() => fileRef.current?.click()} aria-label="Anexar ficheiro"><Paperclip className="h-4 w-4" /></Button>
            </>
          )}
        </div>
        <Button loading={send.isPending} disabled={(!text.trim() && !files.length) || (mode === "message" && !canFree)} onClick={submit}>
          {mode === "note" ? <StickyNote className="h-4 w-4" /> : <Send className="h-4 w-4" />} {mode === "note" ? "Guardar nota" : "Enviar"}
        </Button>
      </div>
      {mode === "message" && !conv.attachments_supported && (
        <div className="mt-1 text-[11px] text-muted">Anexos ainda não são suportados neste canal a partir do CRM.</div>
      )}
      <TemplateDialog open={tplOpen} onOpenChange={setTplOpen} templates={conv.templates} sending={send.isPending}
        onSend={(template) => send.mutate({ template })} />
    </div>
  );
}

function ConversationPane({ id, onBack, onOpenContact }: { id: string; onBack: () => void; onOpenContact: (cid: string) => void }) {
  const qc = useQueryClient();
  const { canWrite, me } = useSession();
  const { data: facets } = useFacets();
  const { data: c, isLoading, refetch } = useQuery({
    queryKey: ["conversation", id],
    queryFn: () => api<ConversationDetail>(`/inbox/conversations/${id}`),
    refetchInterval: 8000,
  });
  const endRef = useRef<HTMLDivElement>(null);
  const read = useMutation({
    mutationFn: () => api(`/inbox/conversations/${id}/read`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["inbox"] });
      qc.invalidateQueries({ queryKey: ["inbox-counts"] });
    },
  });
  useEffect(() => {
    if (c && c.unread_count > 0 && !read.isPending) read.mutate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c?.id, c?.unread_count]);
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [c?.id, c?.messages.length]);
  const patch = useMutation({
    mutationFn: (body: Record<string, unknown>) => api(`/inbox/conversations/${id}`, { method: "PATCH", body }),
    onSuccess: () => {
      refetch();
      qc.invalidateQueries({ queryKey: ["inbox"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (isLoading || !c) return <div className="p-6"><Spinner /></div>;
  const isSales = me?.role === "sales";
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <Button size="icon" variant="ghost" className="lg:hidden" onClick={onBack} aria-label="Voltar à lista"><ArrowLeft className="h-4 w-4" /></Button>
        <ChannelIcon kind={c.channel?.kind} />
        <div className="min-w-0">
          <div className="truncate font-semibold">{c.display_name}</div>
          <div className="truncate text-xs text-muted">{c.channel?.name}{c.subject ? ` · ${c.subject}` : ""}</div>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <Select className="h-8 w-32 text-xs" value={c.status} disabled={!canWrite} onChange={(e) => patch.mutate({ status: e.target.value })} aria-label="Estado da conversa">
            {Object.entries(CONV_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select className="h-8 w-44 text-xs" value={c.assigned_user_id ?? ""} disabled={!canWrite} onChange={(e) => patch.mutate({ assigned_user_id: e.target.value })} aria-label="Responsável">
            <option value="">Sem responsável</option>
            {(isSales ? facets?.owners.filter((o) => o.id === me?.id || o.id === c.assigned_user_id) : facets?.owners)?.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </Select>
          {canWrite && (c.handled_by === "agent" ? (
            <Button size="sm" variant="outline" loading={patch.isPending} onClick={() => patch.mutate({ handled_by: "human" })}><UserCheck className="h-3.5 w-3.5" /> Assumir conversa</Button>
          ) : (
            <Button size="sm" variant="ghost" loading={patch.isPending} onClick={() => patch.mutate({ handled_by: "agent", agent: "rafael" })} title="O agente virtual (API do Rafael) passa a ler e responder a esta conversa"><Bot className="h-3.5 w-3.5" /> Transferir para agente</Button>
          ))}
        </div>
      </div>
      {c.mode_note && (
        <div className="flex items-center gap-2 border-b bg-sky-500/10 px-3 py-1.5 text-xs text-sky-800 dark:text-sky-300">
          <AlertTriangle className="h-3.5 w-3.5" /> {c.mode_note}
        </div>
      )}
      {c.handled_by === "agent" && (
        <div className="flex items-center gap-2 border-b bg-violet-500/10 px-3 py-1.5 text-xs text-violet-800 dark:text-violet-300">
          <Bot className="h-3.5 w-3.5" /> Conversa com o agente virtual «{c.agent}». Responder aqui não a assume: use «Assumir conversa» para pausar o agente.
        </div>
      )}
      {c.opted_out && (
        <div className="border-b bg-red-500/10 px-3 py-1.5 text-xs text-red-700 dark:text-red-300">O contacto pediu para não ser contactado por este canal.</div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-2 scroll-thin">
        {c.messages.map((m) => <Bubble key={m.id} m={m} />)}
        <div ref={endRef} />
      </div>
      {canWrite ? <Composer conv={c} onSent={() => { refetch(); qc.invalidateQueries({ queryKey: ["inbox"] }); }} /> : (
        <div className="border-t p-3 text-center text-xs text-muted">O seu perfil é apenas de consulta.</div>
      )}
      <ContextPanelMobile c={c} onOpenContact={onOpenContact} />
    </div>
  );
}

// ---------------------------------------------------------------- Ficha (painel direito)

function ContextPanel({ c, onOpenContact }: { c: ConversationDetail; onOpenContact: (cid: string) => void }) {
  const qc = useQueryClient();
  const { canWrite } = useSession();
  const { data: contactOpps } = useQuery({
    queryKey: ["contact-opps", c.contact_id],
    queryFn: () => api<{ opportunities: { id: string; title: string; status: string; stage_name: string }[] }>(`/contacts/${c.contact_id}`),
    enabled: !!c.contact_id,
  });
  const link = useMutation({
    mutationFn: (opportunity_id: string) => api(`/inbox/conversations/${c.id}`, { method: "PATCH", body: { opportunity_id } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["conversation", c.id] });
      toast.success("Associação ao funil atualizada.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div className="space-y-4 p-4 text-sm">
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Contacto</div>
        {c.contact ? (
          <div className="space-y-1">
            <div className="font-semibold">{c.contact.full_name}{c.contact.is_demo && <Badge className="ml-2 bg-brand/15 text-brand-600">DEMO</Badge>}</div>
            {c.contact.company_name && <div className="text-muted">{c.contact.company_name}</div>}
            {c.contact.email && <div className="truncate">{c.contact.email}</div>}
            {(c.contact.whatsapp || c.contact.phone) && <div>{c.contact.whatsapp || c.contact.phone}</div>}
            <div className="text-xs text-muted">Origem: {label(SOURCE_LABELS, c.contact.first_source)} · Marketing: {c.contact.consent_marketing === true ? "com consentimento" : c.contact.consent_marketing === false ? "recusado" : "sem registo"}</div>
            {c.contact.tags.length > 0 && <div className="flex flex-wrap gap-1">{c.contact.tags.map((t) => <Badge key={t}>{t}</Badge>)}</div>}
            <Button size="sm" variant="outline" className="mt-1" onClick={() => onOpenContact(c.contact!.id)}><ExternalLink className="h-3.5 w-3.5" /> Abrir ficha</Button>
          </div>
        ) : (
          <div className="text-muted">Ainda sem contacto associado{c.channel?.kind === "webchat" ? " (o visitante ainda não deixou email ou telefone)" : ""}.</div>
        )}
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Oportunidade</div>
        {c.opportunity ? (
          <div className="space-y-1 rounded-lg border p-2">
            <div className="font-medium">{c.opportunity.title}</div>
            <div className="flex items-center gap-1 text-xs">
              <span className="h-2 w-2 rounded-full" style={{ background: c.opportunity.stage_color ?? "#999" }} /> {c.opportunity.stage ?? "—"} · {fmtEUR(c.opportunity.value)}
            </div>
            <div className="text-xs text-muted">Responsável: {c.opportunity.owner_name ?? "—"}{c.opportunity.lead_score != null ? ` · Score ${c.opportunity.lead_score}` : ""}</div>
            {c.opportunity.tags.length > 0 && <div className="flex flex-wrap gap-1">{c.opportunity.tags.map((t) => <Badge key={t}>{t}</Badge>)}</div>}
            <Link to={`/funil?funil=${c.opportunity.pipeline_id}`} className="text-xs text-brand underline">Ver no funil</Link>
          </div>
        ) : <div className="text-muted">Sem oportunidade associada.</div>}
        {canWrite && contactOpps && contactOpps.opportunities.length > 0 && (
          <Select className="mt-2 h-8 text-xs" value={c.opportunity_id ?? ""} onChange={(e) => link.mutate(e.target.value)} aria-label="Associar a oportunidade">
            <option value="">Sem oportunidade</option>
            {contactOpps.opportunities.map((o) => <option key={o.id} value={o.id}>{o.title} · {o.stage_name}</option>)}
          </Select>
        )}
      </div>
      {c.other_conversations.length > 0 && (
        <div>
          <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Outras conversas</div>
          <div className="space-y-1">
            {c.other_conversations.map((o) => (
              <Link key={o.id} to={`/caixa-entrada?c=${o.id}`} className="flex items-center gap-2 rounded-lg border px-2 py-1 text-xs hover:border-brand">
                <ChannelIcon kind={o.channel?.kind} className="h-5 w-5" />
                <span className="truncate">{o.last_preview ?? "—"}</span>
                <span className="ml-auto shrink-0 text-muted">{shortTime(o.last_message_at)}</span>
              </Link>
            ))}
          </div>
        </div>
      )}
      <div className="rounded-lg surface-2 p-2 text-xs text-muted">
        {c.window.free_until && c.window.free_text && !c.window.tag ? <>Resposta livre até {fmtDateTime(c.window.free_until)}.</> : c.window.reason ?? "Sem restrições de janela neste canal."}
      </div>
    </div>
  );
}

function ContextPanelMobile({ c, onOpenContact }: { c: ConversationDetail; onOpenContact: (cid: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-t xl:hidden">
      <button className="w-full px-3 py-1.5 text-left text-xs text-muted" onClick={() => setOpen(!open)}>{open ? "Ocultar ficha" : "Mostrar ficha do contacto e oportunidade"}</button>
      {open && <div className="max-h-72 overflow-y-auto"><ContextPanel c={c} onOpenContact={onOpenContact} /></div>}
    </div>
  );
}

function RightPane({ id, onOpenContact }: { id: string; onOpenContact: (cid: string) => void }) {
  const { data: c } = useQuery({ queryKey: ["conversation", id], queryFn: () => api<ConversationDetail>(`/inbox/conversations/${id}`) });
  if (!c) return null;
  return <ContextPanel c={c} onOpenContact={onOpenContact} />;
}

// ---------------------------------------------------------------- Página

export default function InboxPage() {
  const { canal } = useParams();
  const kind = canal ? PATH_TO_KIND[canal] : undefined;
  const [params, setParams] = useSearchParams();
  const selected = params.get("c");
  const [contact, setContact] = useState<string | null>(null);
  const { isAdmin } = useSession();
  const title = kind ? KIND_META[kind].label : "Caixa de Entrada";
  const select = (id: string | null) => setParams(id ? { c: id } : {});
  const help = useMemo(() => (kind ? `Conversas do canal ${KIND_META[kind].label}.` : "Todas as conversas dos canais ligados, numa só lista."), [kind]);
  return (
    <div className="flex h-[calc(100vh-7rem)] min-h-[520px] flex-col gap-3">
      <div className="flex items-center gap-2">
        <div>
          <h1 className="text-xl font-semibold">{title}</h1>
          <p className="text-sm text-muted">{help}</p>
        </div>
        {isAdmin && <Link to="/canais" className="ml-auto text-sm text-brand underline"><Zap className="mr-1 inline h-3.5 w-3.5" />Canais e respostas rápidas</Link>}
      </div>
      <Card className="flex min-h-0 flex-1 overflow-hidden p-0">
        <div className={cn("w-full shrink-0 border-r lg:w-80", selected && "hidden lg:block")}>
          <ConversationList kind={kind} selected={selected} onSelect={select} />
        </div>
        <div className={cn("min-w-0 flex-1", !selected && "hidden lg:block")}>
          {selected ? <ConversationPane key={selected} id={selected} onBack={() => select(null)} onOpenContact={setContact} /> : (
            <div className="flex h-full items-center justify-center"><Empty title="Escolha uma conversa" icon={<InboxIcon className="h-8 w-8" />} /></div>
          )}
        </div>
        {selected && (
          <div className="hidden w-80 shrink-0 overflow-y-auto border-l xl:block scroll-thin">
            <RightPane id={selected} onOpenContact={setContact} />
          </div>
        )}
      </Card>
      <ContactDrawer contactId={contact} onClose={() => setContact(null)} />
    </div>
  );
}
