import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, MousePointerClick, Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { api, ApiError } from "@/lib/api";
import { SOURCE_LABELS, fmtDateTime, fmtNum, label } from "@/lib/format";
import type { TrackingSite, TrackingTouch } from "@/lib/types";
import { useSession } from "@/state/session";
import { copyText } from "./Forms";

function SiteDialog({ open, onOpenChange, site }: { open: boolean; onOpenChange: (o: boolean) => void; site: TrackingSite | null }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ name: "", domains: "", require_consent: true, is_active: true });
  useEffect(() => {
    if (open) setF(site ? { name: site.name, domains: site.allowed_domains.join(", "), require_consent: site.require_consent, is_active: site.is_active } : { name: "", domains: "", require_consent: true, is_active: true });
  }, [open, site]);
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name, allowed_domains: f.domains.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean), require_consent: f.require_consent, is_active: f.is_active };
      return site ? api(`/tracking/sites/${site.id}`, { method: "PUT", body }) : api("/tracking/sites", { method: "POST", body });
    },
    onSuccess: () => {
      toast.success(site ? "Site atualizado." : "Site criado. Copie o código para o site do cliente.");
      qc.invalidateQueries({ queryKey: ["tracking-sites"] });
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={site ? "Editar site" : "Novo site"}
      description="O script do DX-CRM regista UTMs, gclid/gbraid/wbraid, fbclid, página de entrada e referência, e liga a visita à lead quando o formulário é enviado."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button><Button loading={save.isPending} disabled={!f.name.trim()} onClick={() => save.mutate()}>Guardar</Button></>}>
      <div className="space-y-3">
        <Field label="Nome"><Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: Site institucional" /></Field>
        <Field label="Domínios autorizados" hint="Só são aceites visitas destes domínios (e subdomínios). Vazio = qualquer domínio (não recomendado).">
          <Input value={f.domains} onChange={(e) => setF({ ...f, domains: e.target.value })} placeholder="cliente.pt" />
        </Field>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[#FF6600]" checked={f.require_consent} onChange={(e) => setF({ ...f, require_consent: e.target.checked })} />
          <span>Exigir consentimento (recomendado / RGPD). Sem consentimento de análise nada é guardado; sem consentimento de publicidade os click IDs (gclid, fbclid…) são descartados.</span>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Ativo
        </label>
      </div>
    </Dialog>
  );
}

const CONSENT_SNIPPET = `<script>
  // Exemplo: chamar quando o banner de cookies registar a escolha do visitante
  window.dxTrack = window.dxTrack || function(){(window.dxTrack.q=window.dxTrack.q||[]).push(arguments)};
  dxTrack('consent', { analytics: true, ads: true });
</script>`;

function TrackingInner() {
  const { tenantId } = useSession();
  const [dlg, setDlg] = useState<{ open: boolean; site: TrackingSite | null }>({ open: false, site: null });
  const [siteFilter, setSiteFilter] = useState("");
  const { data: sites, isLoading } = useQuery({ queryKey: ["tracking-sites", tenantId], queryFn: () => api<TrackingSite[]>("/tracking/sites") });
  const { data: touches } = useQuery({
    queryKey: ["tracking-touches", tenantId, siteFilter],
    queryFn: () => api<TrackingTouch[]>("/tracking/touches", { query: { site_id: siteFilter || undefined, limit: 100 } }),
  });
  const siteName = (id: string) => sites?.find((s) => s.id === id)?.name ?? "—";
  return (
    <div className="space-y-4">
      <PageHeader title="Tracking e UTMs" subtitle="Script próprio de atribuição (primeira e última origem), compatível com Google Tag Manager e Consent Mode."
        actions={<Button onClick={() => setDlg({ open: true, site: null })}><Plus className="h-4 w-4" /> Novo site</Button>} />
      {isLoading ? <Spinner /> : !sites?.length ? (
        <Card><Empty title="Sem sites configurados" icon={<MousePointerClick className="h-8 w-8" />}>Crie um site para obter o código de tracking.</Empty></Card>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {sites.map((s) => (
            <Card key={s.id} className="p-4">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <div className="font-semibold">{s.name}</div>
                  <div className="truncate text-sm text-muted">{s.allowed_domains.join(", ") || "Qualquer domínio"}</div>
                </div>
                {s.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
                <Badge className={s.is_active ? "bg-emerald-500/15 text-emerald-700" : ""}>{s.is_active ? "Ativo" : "Inativo"}</Badge>
                <Button size="icon" variant="ghost" onClick={() => setDlg({ open: true, site: s })} aria-label={`Editar ${s.name}`}><Pencil className="h-4 w-4" /></Button>
              </div>
              <div className="mt-2 text-sm text-muted">
                {fmtNum(s.touches)} visitas registadas · {fmtNum(s.linked_touches)} ligadas a contactos
                {s.last_touch_at && ` · última a ${fmtDateTime(s.last_touch_at)}`}
                {" · "}{s.require_consent ? "exige consentimento" : "sem exigência de consentimento"}
              </div>
              <div className="mt-3">
                <div className="mb-1 flex items-center justify-between text-xs font-medium text-muted">
                  <span>Código para o &lt;head&gt; do site ou Tag HTML personalizada no GTM</span>
                  <Button size="sm" variant="ghost" onClick={() => copyText(s.snippet)}><Copy className="h-3.5 w-3.5" /> Copiar</Button>
                </div>
                <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg surface-2 p-2 text-xs">{s.snippet}</pre>
              </div>
            </Card>
          ))}
        </div>
      )}
      <Card className="p-4 text-sm">
        <h3 className="font-semibold">Consentimento</h3>
        <p className="mt-1 text-muted">
          Com «Exigir consentimento», o script só regista visitas depois de o banner de cookies dar autorização. Lê automaticamente o Consent Mode do Google
          (<code>analytics_storage</code> / <code>ad_storage</code> no dataLayer) ou pode ser informado diretamente:
        </p>
        <div className="mt-2 flex items-start gap-2">
          <pre className="flex-1 overflow-x-auto rounded-lg surface-2 p-2 text-xs">{CONSENT_SNIPPET}</pre>
          <Button size="sm" variant="ghost" onClick={() => copyText(CONSENT_SNIPPET)}><Copy className="h-3.5 w-3.5" /></Button>
        </div>
        <p className="mt-2 text-xs text-muted">
          Os formulários do site recebem campos ocultos (dx_visitor_id, utm_*, gclid…) que os webhooks e os formulários do DX-CRM associam à lead.
          O endereço do script depende de PUBLIC_BASE_URL: enquanto o DX-CRM corre só neste computador, o tracking só funciona aqui. Para os websites dos clientes, publique o CRM com HTTPS (ver docs/publicacao.md).
        </p>
      </Card>
      <Card className="p-0">
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <h3 className="font-semibold">Visitas recentes</h3>
          <Select className="ml-auto h-9 w-56" value={siteFilter} onChange={(e) => setSiteFilter(e.target.value)} aria-label="Filtrar por site">
            <option value="">Todos os sites</option>
            {sites?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </div>
        {!touches?.length ? <Empty title="Sem visitas registadas" /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Site</th><th className="px-3 py-2">Origem</th><th className="px-3 py-2">Campanha</th><th className="px-3 py-2">Página de entrada</th><th className="px-3 py-2">Click ID</th><th className="px-3 py-2">Contacto</th></tr>
              </thead>
              <tbody>
                {touches.map((t) => (
                  <tr key={t.id} className="border-t">
                    <td className="whitespace-nowrap px-3 py-2">{fmtDateTime(t.occurred_at)}</td>
                    <td className="px-3 py-2">{siteName(t.site_id)}</td>
                    <td className="px-3 py-2">{label(SOURCE_LABELS, t.source)}{t.attribution.utm_medium ? ` · ${t.attribution.utm_medium}` : ""}</td>
                    <td className="max-w-[12rem] truncate px-3 py-2">{t.attribution.utm_campaign ?? "—"}</td>
                    <td className="max-w-[16rem] truncate px-3 py-2" title={t.attribution.landing_page}>{t.attribution.landing_page ?? "—"}</td>
                    <td className="px-3 py-2">{["gclid", "gbraid", "wbraid", "fbclid"].filter((k) => t.attribution[k]).join(", ") || "—"}</td>
                    <td className="px-3 py-2">{t.contact_name ?? <span className="text-muted">anónimo ({t.visitor_id})</span>}{t.is_demo && <Badge className="ml-1 bg-brand/15 text-brand-600">DEMO</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <SiteDialog open={dlg.open} onOpenChange={(o) => setDlg({ ...dlg, open: o })} site={dlg.site} />
    </div>
  );
}

export default function TrackingPage() {
  return <RequireTenant><TrackingInner /></RequireTenant>;
}
