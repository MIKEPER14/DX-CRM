import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Pencil, Plus, Radio, RefreshCw, Trash2, Zap } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { ChannelIcon } from "@/components/inbox/shared";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";
import { usePipelines } from "@/lib/hooks";
import type { ChannelAdmin, ChannelKind, ChannelKinds, QuickReply } from "@/lib/types";
import { useSession } from "@/state/session";
import { copyText } from "./Forms";

type FormState = { kind: ChannelKind; name: string; config: Record<string, string | boolean>; secrets: Record<string, string> };

function ChannelDialog({ open, onOpenChange, channel, kinds }: { open: boolean; onOpenChange: (o: boolean) => void; channel: ChannelAdmin | null; kinds: ChannelKinds }) {
  const qc = useQueryClient();
  const { data: pipelines } = usePipelines();
  const [f, setF] = useState<FormState>({ kind: "whatsapp", name: "", config: {}, secrets: {} });
  useEffect(() => {
    if (!open) return;
    if (channel) {
      const cfg: Record<string, string | boolean> = {};
      for (const [k, v] of Object.entries(channel.config)) {
        if (k.startsWith("imap_last")) continue;
        cfg[k] = Array.isArray(v) ? v.join(", ") : typeof v === "boolean" ? v : String(v ?? "");
      }
      cfg.create_leads = channel.create_leads;
      setF({ kind: channel.kind, name: channel.name, config: cfg, secrets: {} });
    } else setF({ kind: "whatsapp", name: "", config: { create_leads: true }, secrets: {} });
  }, [open, channel]);
  const spec = kinds.kinds.find((k) => k.kind === f.kind);
  const save = useMutation({
    mutationFn: () => {
      const secrets = Object.fromEntries(Object.entries(f.secrets).filter(([, v]) => v !== ""));
      const body = { kind: f.kind, name: f.name, config: f.config, secrets };
      return channel ? api(`/channels/${channel.id}`, { method: "PATCH", body }) : api("/channels", { method: "POST", body });
    },
    onSuccess: () => {
      toast.success(channel ? "Canal atualizado." : "Canal criado em modo de teste.");
      qc.invalidateQueries({ queryKey: ["channels"] });
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const pipeline = pipelines?.find((p) => p.id === f.config.pipeline_id);
  const setCfg = (k: string, v: string | boolean) => setF({ ...f, config: { ...f.config, [k]: v } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={channel ? `Editar ${channel.name}` : "Novo canal"}
      description="Os tokens e palavras-passe ficam cifrados e nunca voltam a ser mostrados. O canal começa em modo de teste: nada é enviado aos contactos."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button><Button loading={save.isPending} disabled={!f.name.trim()} onClick={() => save.mutate()}>Guardar</Button></>}>
      <div className="max-h-[65vh] space-y-3 overflow-y-auto pr-1">
        {!channel && (
          <Field label="Tipo de canal">
            <Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as ChannelKind, config: { create_leads: e.target.value !== "email" }, secrets: {} })}>
              {kinds.kinds.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Nome"><Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: WhatsApp Comercial" /></Field>
        {spec?.fields.map((fd) => {
          if (fd.secret) {
            const saved = channel?.secrets_set[fd.key];
            return (
              <Field key={fd.key} label={`${fd.label}${fd.required ? " *" : ""}`} hint={fd.help}>
                <Input type="password" autoComplete="new-password" value={f.secrets[fd.key] ?? ""} placeholder={saved ? "•••••• guardado (deixe vazio para manter)" : ""}
                  onChange={(e) => setF({ ...f, secrets: { ...f.secrets, [fd.key]: e.target.value } })} />
              </Field>
            );
          }
          if (fd.type === "bool")
            return (
              <label key={fd.key} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={!!f.config[fd.key]} onChange={(e) => setCfg(fd.key, e.target.checked)} /> {fd.label}
              </label>
            );
          return (
            <Field key={fd.key} label={`${fd.label}${fd.required ? " *" : ""}`} hint={fd.help}>
              {fd.type === "textarea" ? <Textarea rows={2} value={String(f.config[fd.key] ?? "")} onChange={(e) => setCfg(fd.key, e.target.value)} />
                : <Input type={fd.type === "number" ? "number" : "text"} value={String(f.config[fd.key] ?? "")} onChange={(e) => setCfg(fd.key, e.target.value)} />}
            </Field>
          );
        })}
        <div className="border-t pt-3">
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[#FF6600]" checked={!!f.config.create_leads} onChange={(e) => setCfg("create_leads", e.target.checked)} />
            <span>Criar contacto, lead e oportunidade quando escreve alguém que ainda não está no CRM{f.kind === "webchat" ? " (quando o visitante deixa email ou telefone)" : ""}.</span>
          </label>
          {!!f.config.create_leads && (
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <Field label="Funil">
                <Select value={String(f.config.pipeline_id ?? "")} onChange={(e) => setF({ ...f, config: { ...f.config, pipeline_id: e.target.value, stage_id: "" } })}>
                  <option value="">Funil predefinido</option>
                  {pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </Field>
              <Field label="Fase de entrada">
                <Select value={String(f.config.stage_id ?? "")} disabled={!pipeline} onChange={(e) => setCfg("stage_id", e.target.value)}>
                  <option value="">Primeira fase</option>
                  {pipeline?.stages.filter((s) => s.kind === "open").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
              </Field>
            </div>
          )}
        </div>
      </div>
    </Dialog>
  );
}

function ModeDialog({ channel, onOpenChange }: { channel: ChannelAdmin | null; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  useEffect(() => setConfirm(false), [channel]);
  const m = useMutation({
    mutationFn: () => api(`/channels/${channel!.id}/mode`, { method: "POST", body: { mode: "live", confirm } }),
    onSuccess: () => {
      toast.success("Canal em modo de produção. As respostas passam a ser enviadas.");
      qc.invalidateQueries({ queryKey: ["channels"] });
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Dialog open={!!channel} onOpenChange={onOpenChange} title="Ativar modo de produção"
      description="Em produção, as respostas escritas na caixa de entrada (e pelo agente virtual, se autorizado) são enviadas aos contactos reais através da plataforma."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button><Button variant="danger" disabled={!confirm} loading={m.isPending} onClick={() => m.mutate()}>Ativar produção</Button></>}>
      <div className="space-y-2 text-sm">
        <p>Antes de ativar, o CRM faz um teste de ligação (só leitura). As regras da plataforma continuam a aplicar-se: janela de 24 h, modelos aprovados e pedidos de exclusão.</p>
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[#FF6600]" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
          <span>Confirmo que «{channel?.name}» pode enviar mensagens reais aos contactos.</span>
        </label>
      </div>
    </Dialog>
  );
}

function ChannelCard({ ch, onEdit, onLive, labels }: { ch: ChannelAdmin; onEdit: () => void; onLive: () => void; labels: Record<string, string> }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["channels"] });
  const act = (path: string, body?: unknown, msg?: (d: Record<string, unknown>) => string) =>
    api<Record<string, unknown>>(path, { method: "POST", body }).then((d) => {
      toast.success(msg ? msg(d) : "Feito.");
      refresh();
    }).catch((e: ApiError) => toast.error(e.message));
  const test = useMutation({
    mutationFn: () => api<{ ok: boolean; message: string }>(`/channels/${ch.id}/test`, { method: "POST" }),
    onSuccess: (d) => { (d.ok ? toast.success : toast.error)(d.message); refresh(); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const toggle = useMutation({
    mutationFn: () => api(`/channels/${ch.id}`, { method: "PATCH", body: { enabled: !ch.enabled } }),
    onSuccess: refresh,
    onError: (e: ApiError) => toast.error(e.message),
  });
  const del = useMutation({
    mutationFn: () => api(`/channels/${ch.id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Canal eliminado."); refresh(); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Card className="p-4">
      <div className="flex items-start gap-2">
        <ChannelIcon kind={ch.kind} className="h-8 w-8" />
        <div className="min-w-0 flex-1">
          <div className="font-semibold">{ch.name}</div>
          <div className="truncate text-xs text-muted">{ch.kind_label} · {ch.kind === "webchat" ? "chave pública" : "ID"} {ch.external_id}</div>
        </div>
        {ch.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
        <Badge className={ch.mode === "live" ? "bg-red-500/15 text-red-700" : "bg-sky-500/15 text-sky-700"}>{ch.mode === "live" ? "Produção" : "Teste"}</Badge>
        {!ch.enabled && <Badge>Desativado</Badge>}
      </div>
      <div className="mt-2 space-y-1 text-xs text-muted">
        <div>{fmtNum(ch.conversations)} conversas{ch.templates != null ? ` · ${fmtNum(ch.templates)} modelos` : ""}{ch.last_poll_at ? ` · última leitura ${fmtDateTime(ch.last_poll_at)}` : ""}</div>
        {ch.is_demo && <div>Canal de demonstração: não tem ligação real e nunca envia mensagens.</div>}
        {!ch.is_demo && ch.missing.length > 0 && ch.kind !== "webchat" && <div className="text-amber-700 dark:text-amber-400">Pendente: falta {ch.missing.map((m) => labels[m] ?? m).join(", ")}.</div>}
        {ch.status === "error" && ch.last_error && <div className="text-red-600">Erro: {ch.last_error}</div>}
      </div>
      {ch.snippet && (
        <div className="mt-2">
          <div className="mb-1 flex items-center justify-between text-xs font-medium text-muted">
            <span>Código para o website (antes de &lt;/body&gt;)</span>
            <Button size="sm" variant="ghost" onClick={() => copyText(ch.snippet!)}><Copy className="h-3.5 w-3.5" /> Copiar</Button>
          </div>
          <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg surface-2 p-2 text-xs">{ch.snippet}</pre>
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-1.5">
        <Button size="sm" variant="outline" onClick={onEdit}><Pencil className="h-3.5 w-3.5" /> Editar</Button>
        {ch.kind !== "webchat" && !ch.is_demo && <Button size="sm" variant="outline" loading={test.isPending} onClick={() => test.mutate()}>Testar ligação</Button>}
        {ch.kind === "whatsapp" && !ch.is_demo && (
          <Button size="sm" variant="outline" onClick={() => act(`/channels/${ch.id}/templates/sync`, undefined, (d) => `${d.synced} modelos sincronizados.`)}><RefreshCw className="h-3.5 w-3.5" /> Modelos</Button>
        )}
        {ch.kind === "email" && !ch.is_demo && ch.enabled && (
          <Button size="sm" variant="outline" onClick={() => act(`/channels/${ch.id}/poll`, undefined, (d) => String(d.message))}><RefreshCw className="h-3.5 w-3.5" /> Ler agora</Button>
        )}
        {ch.mode === "live" ? (
          <Button size="sm" variant="outline" onClick={() => act(`/channels/${ch.id}/mode`, { mode: "test" }, () => "Canal em modo de teste.")}>Voltar a teste</Button>
        ) : ch.live_available ? (
          <Button size="sm" variant="outline" onClick={onLive}><Radio className="h-3.5 w-3.5" /> Produção…</Button>
        ) : null}
        <Button size="sm" variant="ghost" loading={toggle.isPending} onClick={() => toggle.mutate()}>{ch.enabled ? "Desativar" : "Ativar"}</Button>
        {ch.conversations === 0 && (
          <Button size="sm" variant="ghost" className="text-red-600" loading={del.isPending} onClick={() => { if (window.confirm(`Eliminar o canal «${ch.name}»?`)) del.mutate(); }} aria-label={`Eliminar ${ch.name}`}><Trash2 className="h-3.5 w-3.5" /></Button>
        )}
      </div>
    </Card>
  );
}

function QuickReplies() {
  const qc = useQueryClient();
  const { tenantId } = useSession();
  const { data } = useQuery({ queryKey: ["quick-replies", tenantId], queryFn: () => api<QuickReply[]>("/inbox/quick-replies") });
  const [edit, setEdit] = useState<{ open: boolean; row: QuickReply | null }>({ open: false, row: null });
  const [f, setF] = useState({ shortcut: "", title: "", body: "" });
  useEffect(() => {
    if (edit.open) setF(edit.row ? { shortcut: edit.row.shortcut, title: edit.row.title, body: edit.row.body } : { shortcut: "", title: "", body: "" });
  }, [edit]);
  const save = useMutation({
    mutationFn: () => (edit.row ? api(`/inbox/quick-replies/${edit.row.id}`, { method: "PUT", body: f }) : api("/inbox/quick-replies", { method: "POST", body: f })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["quick-replies"] }); setEdit({ open: false, row: null }); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/inbox/quick-replies/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["quick-replies"] }),
  });
  return (
    <Card className="p-0">
      <div className="flex items-center gap-2 border-b p-3">
        <Zap className="h-4 w-4 text-brand" />
        <h3 className="font-semibold">Respostas rápidas</h3>
        <span className="text-xs text-muted">Na caixa de entrada, escreva / seguido do atalho.</span>
        <Button size="sm" className="ml-auto" onClick={() => setEdit({ open: true, row: null })}><Plus className="h-3.5 w-3.5" /> Nova</Button>
      </div>
      {!data?.length ? <Empty title="Sem respostas rápidas" /> : (
        <div className="divide-y">
          {data.map((q) => (
            <div key={q.id} className="flex items-start gap-2 px-3 py-2 text-sm">
              <span className="font-mono text-xs text-brand">/{q.shortcut}</span>
              <div className="min-w-0 flex-1"><div className="font-medium">{q.title}</div><div className="truncate text-muted">{q.body}</div></div>
              <Button size="icon" variant="ghost" onClick={() => setEdit({ open: true, row: q })} aria-label={`Editar ${q.shortcut}`}><Pencil className="h-4 w-4" /></Button>
              <Button size="icon" variant="ghost" onClick={() => del.mutate(q.id)} aria-label={`Eliminar ${q.shortcut}`}><Trash2 className="h-4 w-4" /></Button>
            </div>
          ))}
        </div>
      )}
      <Dialog open={edit.open} onOpenChange={(o) => setEdit({ ...edit, open: o })} title={edit.row ? "Editar resposta rápida" : "Nova resposta rápida"}
        footer={<><Button variant="ghost" onClick={() => setEdit({ open: false, row: null })}>Cancelar</Button><Button loading={save.isPending} disabled={!f.shortcut || !f.title || !f.body} onClick={() => save.mutate()}>Guardar</Button></>}>
        <div className="space-y-3">
          <Field label="Atalho" hint="Letras minúsculas, números, - e _."><Input value={f.shortcut} onChange={(e) => setF({ ...f, shortcut: e.target.value.toLowerCase().replace(/[^a-z0-9_-]/g, "") })} /></Field>
          <Field label="Título"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Texto"><Textarea rows={4} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
        </div>
      </Dialog>
    </Card>
  );
}

function ChannelsInner() {
  const { tenantId } = useSession();
  const { data: kinds } = useQuery({ queryKey: ["channel-kinds"], queryFn: () => api<ChannelKinds>("/channels/kinds"), staleTime: 60000 });
  const { data, isLoading } = useQuery({ queryKey: ["channels", tenantId], queryFn: () => api<ChannelAdmin[]>("/channels") });
  const [dlg, setDlg] = useState<{ open: boolean; ch: ChannelAdmin | null }>({ open: false, ch: null });
  const [live, setLive] = useState<ChannelAdmin | null>(null);
  const fieldLabels = Object.fromEntries((kinds?.kinds ?? []).flatMap((k) => k.fields.map((f) => [f.key, f.label])));
  return (
    <div className="space-y-4">
      <PageHeader title="Canais de comunicação" subtitle="WhatsApp Business, Facebook Messenger, Instagram Direct, email e chat do website. Todos começam em modo de teste."
        actions={<Button onClick={() => setDlg({ open: true, ch: null })} disabled={!kinds}><Plus className="h-4 w-4" /> Novo canal</Button>} />
      {isLoading ? <Spinner /> : !data?.length ? (
        <Card><Empty title="Sem canais configurados">Crie um canal para receber mensagens na caixa de entrada.</Empty></Card>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {data.map((c) => <ChannelCard key={c.id} ch={c} labels={fieldLabels} onEdit={() => setDlg({ open: true, ch: c })} onLive={() => setLive(c)} />)}
        </div>
      )}
      {kinds && (
        <Card className="p-4 text-sm">
          <h3 className="font-semibold">Webhook da Meta (WhatsApp, Messenger e Instagram)</h3>
          <p className="mt-1 text-muted">No painel da app Meta › Webhooks, configure este URL de retorno e o token de verificação definido em META_WEBHOOK_VERIFY_TOKEN no ficheiro .env.</p>
          <div className="mt-2 flex items-center gap-2">
            <code className="flex-1 overflow-x-auto rounded-lg surface-2 px-2 py-1 text-xs">{kinds.webhook.callback_url}</code>
            <Button size="sm" variant="ghost" onClick={() => copyText(kinds.webhook.callback_url)}><Copy className="h-3.5 w-3.5" /></Button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2 text-xs">
            <Badge className={kinds.webhook.verify_token_set ? "bg-emerald-500/15 text-emerald-700" : "bg-amber-500/15 text-amber-700"}>Token de verificação {kinds.webhook.verify_token_set ? "definido" : "em falta"}</Badge>
            <Badge className={kinds.webhook.app_secret_set ? "bg-emerald-500/15 text-emerald-700" : "bg-amber-500/15 text-amber-700"}>META_APP_SECRET {kinds.webhook.app_secret_set ? "definido" : "em falta"}</Badge>
            <span className="text-muted">Campos: WhatsApp «messages» · Messenger «messages» · Instagram «messages»</span>
          </div>
          <p className="mt-2 text-xs text-muted">{kinds.webhook.public_note} Guia completo: docs/canais-comunicacao.md.</p>
        </Card>
      )}
      <QuickReplies />
      {kinds && <ChannelDialog open={dlg.open} onOpenChange={(o) => setDlg({ ...dlg, open: o })} channel={dlg.ch} kinds={kinds} />}
      <ModeDialog channel={live} onOpenChange={(o) => !o && setLive(null)} />
    </div>
  );
}

export default function ChannelsPage() {
  return <RequireTenant><ChannelsInner /></RequireTenant>;
}
