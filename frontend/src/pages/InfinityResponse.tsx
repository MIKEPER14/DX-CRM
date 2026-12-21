import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownToLine, ArrowUpFromLine, Copy, Download, KeyRound, RefreshCw, Upload } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Field, Input, PageHeader, Spinner } from "@/components/ui";
import { api, apiDownload, ApiError, apiUpload } from "@/lib/api";
import { fmtDateTime, fmtNum, LEAD_STATUS } from "@/lib/format";
import { useSession } from "@/state/session";

interface Conn {
  id: string; mode: "test" | "live"; status: "pending" | "ok" | "error"; last_error: string | null;
  location_id: string | null; api_version: string; token_set: boolean; missing: string[];
  status_map: Record<string, string>; csv_map: Record<string, string>; csv_fields: Record<string, string>;
  statuses: string[]; linked_contacts: number; webhook_url: string; webhook_secret: string | null;
  last_pull_at: string | null; last_push_at: string | null; stats: Record<string, Record<string, number> | number>;
  is_demo: boolean;
}
type Counts = Record<string, number>;

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const COUNT_LABELS: Record<string, string> = {
  created: "criados", updated: "atualizados", unchanged: "sem alterações", skipped: "ignorados", sent: "enviados",
  would_send: "seriam enviados", errors: "erros",
};
const summary = (c: Counts) => Object.entries(c).filter(([k, v]) => typeof v === "number" && COUNT_LABELS[k]).map(([k, v]) => `${v} ${COUNT_LABELS[k]}`).join(" · ");

export default function InfinityResponsePage() {
  return (
    <div className="space-y-4">
      <PageHeader
        title="Infinity Response"
        subtitle="Sincronização de contactos, estados e etiquetas com a Infinity Response (plataforma HighLevel), por API oficial, ficheiros CSV/Excel ou webhook."
      />
      <RequireTenant><Content /></RequireTenant>
    </div>
  );
}

function Content() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const { data: c, isLoading } = useQuery({ queryKey: ["infinity", tenantId], queryFn: () => api<Conn>("/infinity") });
  const set = (d: Conn) => qc.setQueryData(["infinity", tenantId], d);
  const [cfg, setCfg] = useState({ location_id: "", api_version: "", token: "" });
  const [maps, setMaps] = useState<{ status: Record<string, string>; csv: Record<string, string> } | null>(null);
  useEffect(() => {
    if (c) {
      setCfg({ location_id: c.location_id ?? "", api_version: c.api_version, token: "" });
      setMaps({ status: c.status_map, csv: c.csv_map });
    }
  }, [c]);
  const [confirm, setConfirm] = useState<null | "live" | "push">(null);
  const [secret, setSecret] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Conn>("/infinity", { method: "PUT", body }),
    onSuccess: (d) => { set(d); toast.success("Configuração guardada."); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const test = useMutation({
    mutationFn: () => api<{ ok: boolean; message: string; connection: Conn }>("/infinity/test", { method: "POST" }),
    onSuccess: (r) => { set(r.connection); if (r.ok) toast.success(r.message); else toast.error(r.message); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const mode = useMutation({
    mutationFn: (m: "test" | "live") => api<Conn>("/infinity/mode", { method: "POST", body: { mode: m, confirm: true } }),
    onSuccess: (d) => { set(d); setConfirm(null); toast.success(d.mode === "live" ? "Modo de produção ativo." : "Modo de teste ativo."); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const push = useMutation({
    mutationFn: () => api<Counts & { mode: string; error_details: string[] }>("/infinity/push", { method: "POST", body: { confirm: true } }),
    onSuccess: (r) => { setConfirm(null); toast.success(`${r.mode === "live" ? "Envio" : "Simulação"}: ${summary(r)}`); qc.invalidateQueries({ queryKey: ["infinity"] }); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const pull = useMutation({
    mutationFn: () => api<Counts>("/infinity/pull", { method: "POST" }),
    onSuccess: (r) => { toast.success(`Importação: ${summary(r)}`); qc.invalidateQueries({ queryKey: ["infinity"] }); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const importFile = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append("file", f); return apiUpload<Counts>("/infinity/import", fd); },
    onSuccess: (r) => { toast.success(`Ficheiro importado: ${summary(r)}`); qc.invalidateQueries({ queryKey: ["infinity"] }); },
    onError: (e) => toast.error(errMsg(e)),
  });
  const reveal = useMutation({
    mutationFn: (rotate: boolean) => api<Conn>(rotate ? "/infinity/webhook/rotate" : "/infinity/webhook/reveal", { method: "POST" }),
    onSuccess: (d) => setSecret(d.webhook_secret),
    onError: (e) => toast.error(errMsg(e)),
  });

  if (isLoading || !c || !maps) return <Spinner />;
  const apiReady = c.missing.length === 0 && !c.is_demo;
  const copy = (v: string) => navigator.clipboard.writeText(v).then(() => toast.success("Copiado."));
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="flex-1 font-semibold">Ligação por API (HighLevel)</h3>
          <Badge className={c.status === "ok" ? "bg-emerald-500/15 text-emerald-700" : c.status === "error" ? "bg-red-500/15 text-red-700" : "bg-amber-500/15 text-amber-700"}>
            {c.status === "ok" ? "Ligada" : c.status === "error" ? "Erro" : "Pendente"}
          </Badge>
          <Badge className={c.mode === "live" ? "bg-red-500/15 text-red-700" : "bg-amber-500/15 text-amber-700"}>{c.mode === "live" ? "Produção" : "Teste"}</Badge>
          {c.is_demo && <Badge className="bg-brand/15">DEMONSTRAÇÃO</Badge>}
        </div>
        <p className="mt-2 text-xs text-muted">
          A Infinity Response funciona sobre a HighLevel. Na subconta do cliente, crie um <strong>token de integração privada</strong> (Definições › Integrações privadas) com a permissão de contactos e copie o <strong>Location ID</strong>. Sem token, use os ficheiros ou o webhook ao lado.
        </p>
        {c.last_error && <p className="mt-2 text-xs text-red-600">{c.last_error}</p>}
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <Field label="Location ID (subconta)"><Input value={cfg.location_id} onChange={(e) => setCfg({ ...cfg, location_id: e.target.value })} /></Field>
          <Field label="Versão da API" hint="Cabeçalho Version da documentação oficial."><Input value={cfg.api_version} onChange={(e) => setCfg({ ...cfg, api_version: e.target.value })} /></Field>
          <Field label="Token de integração privada" hint={c.token_set ? "Guardado e cifrado. Preencha só para substituir." : undefined} className="sm:col-span-2">
            <Input type="password" autoComplete="off" placeholder={c.token_set ? "••••••" : "pit-…"} value={cfg.token} onChange={(e) => setCfg({ ...cfg, token: e.target.value })} />
          </Field>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" loading={save.isPending} onClick={() => save.mutate({ location_id: cfg.location_id, api_version: cfg.api_version, ...(cfg.token ? { token: cfg.token } : {}) })}>Guardar</Button>
          <Button size="sm" variant="outline" disabled={!apiReady} loading={test.isPending} onClick={() => test.mutate()}>Testar ligação</Button>
          {c.mode === "test"
            ? <Button size="sm" variant="outline" disabled={!apiReady} onClick={() => setConfirm("live")}>Ativar produção</Button>
            : <Button size="sm" variant="outline" loading={mode.isPending} onClick={() => mode.mutate("test")}>Voltar a teste</Button>}
        </div>
        {c.missing.length > 0 && !c.is_demo && <p className="mt-2 text-xs text-amber-700">Pendente: {c.missing.join(", ")}.</p>}
        <div className="mt-4 grid gap-2 sm:grid-cols-2">
          <div className="rounded-lg border p-3">
            <div className="flex items-center gap-2 text-sm font-medium"><ArrowDownToLine className="h-4 w-4" /> Importar da Infinity Response</div>
            <p className="mt-1 text-xs text-muted">Lê contactos (só leitura) e junta-os ao CRM sem duplicados. Última: {fmtDateTime(c.last_pull_at)}</p>
            <Button size="sm" variant="outline" className="mt-2" disabled={!apiReady} loading={pull.isPending} onClick={() => pull.mutate()}><RefreshCw className="h-4 w-4" /> Importar agora</Button>
          </div>
          <div className="rounded-lg border p-3">
            <div className="flex items-center gap-2 text-sm font-medium"><ArrowUpFromLine className="h-4 w-4" /> Enviar para a Infinity Response</div>
            <p className="mt-1 text-xs text-muted">Envia só contactos novos ou alterados desde a última troca. Último: {fmtDateTime(c.last_push_at)}</p>
            <Button size="sm" variant="outline" className="mt-2" disabled={c.missing.length > 0 && c.mode === "live"} loading={push.isPending} onClick={() => (c.mode === "live" ? setConfirm("push") : push.mutate())}>
              {c.mode === "live" ? "Enviar contactos" : "Simular envio"}
            </Button>
          </div>
        </div>
        <p className="mt-3 text-xs text-muted">{fmtNum(c.linked_contacts)} contactos do CRM estão ligados a contactos da Infinity Response.</p>
      </Card>

      <div className="space-y-4">
        <Card className="p-4">
          <h3 className="font-semibold">Ficheiros CSV/Excel</h3>
          <p className="mt-1 text-xs text-muted">Alternativa sem API: exporte os contactos da Infinity Response para CSV e importe-os aqui, ou exporte do CRM para importar lá. As colunas seguem o mapeamento abaixo.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <input ref={fileRef} type="file" accept=".csv,.xlsx" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile.mutate(f); e.target.value = ""; }} />
            <Button size="sm" variant="outline" loading={importFile.isPending} onClick={() => fileRef.current?.click()}><Upload className="h-4 w-4" /> Importar ficheiro</Button>
            <Button size="sm" variant="outline" onClick={() => apiDownload("/infinity/export", { fmt: "csv" }).catch((e) => toast.error(errMsg(e)))}><Download className="h-4 w-4" /> Exportar CSV</Button>
            <Button size="sm" variant="outline" onClick={() => apiDownload("/infinity/export", { fmt: "xlsx" }).catch((e) => toast.error(errMsg(e)))}><Download className="h-4 w-4" /> Exportar Excel</Button>
            <Button size="sm" variant="ghost" onClick={() => apiDownload("/infinity/export", { fmt: "csv", consent_only: true }).catch((e) => toast.error(errMsg(e)))}>Só com consentimento</Button>
          </div>
        </Card>
        <Card className="p-4">
          <h3 className="font-semibold">Webhook autorizado</h3>
          <p className="mt-1 text-xs text-muted">Num workflow da Infinity Response, adicione a ação «Webhook» (POST) com este URL e o cabeçalho <code>X-DX-Webhook-Token</code>. Funciona quando o CRM estiver publicado com HTTPS (ver docs/publicacao.md).</p>
          <div className="mt-2 flex items-center gap-2">
            <Input readOnly value={c.webhook_url} className="font-mono text-xs" />
            <Button size="icon" variant="outline" title="Copiar" onClick={() => copy(c.webhook_url)}><Copy className="h-4 w-4" /></Button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {secret ? (
              <>
                <code className="rounded bg-black/5 px-2 py-1 text-xs dark:bg-white/10">{secret}</code>
                <Button size="sm" variant="ghost" onClick={() => copy(secret)}><Copy className="h-4 w-4" /> Copiar</Button>
              </>
            ) : (
              <Button size="sm" variant="outline" loading={reveal.isPending} onClick={() => reveal.mutate(false)}><KeyRound className="h-4 w-4" /> Mostrar segredo</Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => reveal.mutate(true)}>Gerar novo segredo</Button>
          </div>
          <p className="mt-2 text-xs text-muted">Campos aceites: contact_id, first_name, last_name, email, phone, tags (ou os nomes da API: id, firstName…). Webhooks recebidos: {fmtNum(Number(c.stats.webhook_received ?? 0))}.</p>
        </Card>
      </div>

      <Card className="p-4">
        <h3 className="font-semibold">Mapeamento de estados</h3>
        <p className="mt-1 text-xs text-muted">O estado da lead no CRM é enviado como etiqueta; quando a etiqueta chega da Infinity Response, o estado é atualizado no CRM.</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {c.statuses.map((s) => (
            <Field key={s} label={LEAD_STATUS[s]?.label ?? s}>
              <Input value={maps.status[s] ?? ""} onChange={(e) => setMaps({ ...maps, status: { ...maps.status, [s]: e.target.value } })} />
            </Field>
          ))}
        </div>
        <Button size="sm" className="mt-3" loading={save.isPending} onClick={() => save.mutate({ status_map: maps.status })}>Guardar estados</Button>
      </Card>
      <Card className="p-4">
        <h3 className="font-semibold">Mapeamento de colunas (ficheiros)</h3>
        <p className="mt-1 text-xs text-muted">Nome da coluna no ficheiro para cada campo do CRM. Por omissão, os nomes da exportação da plataforma.</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {Object.entries(c.csv_fields).map(([k, label]) => (
            <Field key={k} label={label}>
              <Input value={maps.csv[k] ?? ""} onChange={(e) => setMaps({ ...maps, csv: { ...maps.csv, [k]: e.target.value } })} />
            </Field>
          ))}
        </div>
        <Button size="sm" className="mt-3" loading={save.isPending} onClick={() => save.mutate({ csv_map: maps.csv })}>Guardar colunas</Button>
      </Card>

      <Dialog
        open={confirm !== null}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm === "live" ? "Ativar modo de produção" : "Confirmar envio"}
        footer={<><Button variant="ghost" onClick={() => setConfirm(null)}>Cancelar</Button>
          <Button loading={mode.isPending || push.isPending} onClick={() => (confirm === "live" ? mode.mutate("live") : push.mutate())}>{confirm === "live" ? "Ativar" : "Enviar"}</Button></>}
      >
        <p className="text-sm">
          {confirm === "live"
            ? "Em produção, «Enviar contactos» cria ou atualiza contactos na subconta da Infinity Response (dados e etiquetas). A ligação é testada antes de ativar."
            : "Os contactos novos ou alterados vão ser criados ou atualizados na Infinity Response."}
        </p>
      </Dialog>
    </div>
  );
}
