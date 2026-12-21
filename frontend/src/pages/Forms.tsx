import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ClipboardList, Code2, Copy, CopyPlus, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";
import { useFacets, usePipelines } from "@/lib/hooks";
import type { FormFieldDef, LeadForm } from "@/lib/types";
import { useSession } from "@/state/session";

const FIELD_TYPES: Record<FormFieldDef["type"], string> = {
  text: "Texto",
  email: "Email",
  tel: "Telefone",
  textarea: "Texto longo",
  select: "Lista de opções",
  number: "Número",
  checkbox: "Caixa de seleção",
};
/** Chaves reconhecidas pela entrada de leads (as restantes vão para a mensagem). */
const KNOWN_KEYS = ["name", "first_name", "last_name", "email", "phone", "company", "message", "service", "budget"];

export function copyText(text: string) {
  navigator.clipboard?.writeText(text).then(() => toast.success("Copiado."), () => toast.error("Não foi possível copiar."));
}

const slug = (s: string) =>
  s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "f_$1").slice(0, 40) || "campo";

const DEFAULT_FIELDS: FormFieldDef[] = [
  { key: "name", label: "Nome", type: "text", required: true, options: [], placeholder: null },
  { key: "email", label: "Email", type: "email", required: true, options: [], placeholder: null },
  { key: "phone", label: "Telefone", type: "tel", required: false, options: [], placeholder: null },
  { key: "message", label: "Mensagem", type: "textarea", required: false, options: [], placeholder: null },
];

type Draft = Omit<LeadForm, "id" | "is_demo" | "public_key" | "submissions" | "last_submission_at" | "page_url" | "embed_code" | "iframe_code">;

const toBody = (f: Draft) => ({
  name: f.name,
  title: f.title || null,
  description: f.description || null,
  fields: f.fields.map((x) => ({ ...x, placeholder: x.placeholder || null, options: x.type === "select" ? x.options : [] })),
  submit_label: f.submit_label,
  success_message: f.success_message,
  redirect_url: f.redirect_url || null,
  consent_text: f.consent_text || null,
  consent_required: f.consent_required,
  allowed_domains: f.allowed_domains,
  pipeline_id: f.pipeline_id,
  stage_id: f.stage_id,
  default_tags: f.default_tags,
  assign_owner_ids: f.assign_owner_ids,
  is_active: f.is_active,
});

function FormBuilder({ open, onOpenChange, form }: { open: boolean; onOpenChange: (o: boolean) => void; form: LeadForm | null }) {
  const qc = useQueryClient();
  const { data: pipelines } = usePipelines();
  const { data: facets } = useFacets();
  const blank = (): Draft => {
    const p = pipelines?.find((x) => x.is_default) ?? pipelines?.[0];
    return {
      name: "", title: "Peça uma proposta", description: null, fields: DEFAULT_FIELDS, submit_label: "Enviar",
      success_message: "Obrigado! Entraremos em contacto brevemente.", redirect_url: null,
      consent_text: "Aceito ser contactado(a) e o tratamento dos meus dados para este pedido, nos termos da Política de Privacidade.",
      consent_required: true, allowed_domains: [], pipeline_id: p?.id ?? "", stage_id: p?.stages[0]?.id ?? "",
      default_tags: [], assign_owner_ids: [], is_active: true,
    };
  };
  const [f, setF] = useState<Draft>(blank);
  const [domains, setDomains] = useState("");
  const [tags, setTags] = useState("");
  useEffect(() => {
    if (!open) return;
    const d = form ? { ...form } : blank();
    setF(d);
    setDomains(d.allowed_domains.join(", "));
    setTags(d.default_tags.join(", "));
  }, [open, form, pipelines]); // eslint-disable-line react-hooks/exhaustive-deps
  const pipeline = pipelines?.find((p) => p.id === f.pipeline_id);
  const setField = (i: number, patch: Partial<FormFieldDef>) => setF({ ...f, fields: f.fields.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  const move = (i: number, d: number) => {
    const arr = [...f.fields];
    [arr[i], arr[i + d]] = [arr[i + d], arr[i]];
    setF({ ...f, fields: arr });
  };
  const keys = f.fields.map((x) => x.key);
  const dupKey = keys.find((k, i) => keys.indexOf(k) !== i);
  const hasContact = f.fields.some((x) => x.type === "email" || x.type === "tel" || x.key === "email" || x.key === "phone");
  const save = useMutation({
    mutationFn: () => {
      const body = toBody({
        ...f,
        allowed_domains: domains.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean),
        default_tags: tags.split(",").map((x) => x.trim()).filter(Boolean),
      });
      return form ? api<LeadForm>(`/forms/${form.id}`, { method: "PUT", body }) : api<LeadForm>("/forms", { method: "POST", body });
    },
    onSuccess: () => {
      toast.success(form ? "Formulário atualizado." : "Formulário criado.");
      qc.invalidateQueries({ queryKey: ["forms"] });
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title={form ? "Editar formulário" : "Novo formulário"}
      description="Formulário alojado pelo DX-CRM, para incorporar no site do cliente. Cada envio cria uma lead no funil escolhido."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={save.isPending} disabled={!f.name.trim() || !f.stage_id || !!dupKey || !hasContact || f.fields.length === 0} onClick={() => save.mutate()}>Guardar</Button>
        </>
      }>
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nome interno"><Input value={f.name} autoFocus onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: Pedido de orçamento — site" /></Field>
          <Field label="Título apresentado"><Input value={f.title ?? ""} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Descrição" className="sm:col-span-2"><Textarea rows={2} value={f.description ?? ""} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        </div>
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted">Campos</span>
            <Button size="sm" variant="outline" disabled={f.fields.length >= 30}
              onClick={() => setF({ ...f, fields: [...f.fields, { key: `campo_${f.fields.length + 1}`, label: "Novo campo", type: "text", required: false, options: [], placeholder: null }] })}>
              <Plus className="h-4 w-4" /> Campo
            </Button>
          </div>
          <div className="space-y-2">
            {f.fields.map((x, i) => (
              <div key={i} className="rounded-lg border p-2">
                <div className="grid gap-2 sm:grid-cols-[1fr_9rem_9rem_auto]">
                  <Input aria-label="Rótulo" value={x.label} onChange={(e) => setField(i, { label: e.target.value, ...(form || KNOWN_KEYS.includes(x.key) ? {} : { key: slug(e.target.value) }) })} />
                  <Input aria-label="Chave" className="font-mono text-xs" value={x.key} onChange={(e) => setField(i, { key: e.target.value.toLowerCase() })} />
                  <Select aria-label="Tipo" value={x.type} onChange={(e) => setField(i, { type: e.target.value as FormFieldDef["type"] })}>
                    {Object.entries(FIELD_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </Select>
                  <div className="flex items-center gap-1">
                    <label className="flex items-center gap-1 text-xs"><input type="checkbox" className="accent-[#FF6600]" checked={x.required} onChange={(e) => setField(i, { required: e.target.checked })} /> Obrigatório</label>
                    <Button size="icon" variant="ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Subir"><ArrowUp className="h-4 w-4" /></Button>
                    <Button size="icon" variant="ghost" disabled={i === f.fields.length - 1} onClick={() => move(i, 1)} aria-label="Descer"><ArrowDown className="h-4 w-4" /></Button>
                    <Button size="icon" variant="ghost" className="text-red-600" onClick={() => setF({ ...f, fields: f.fields.filter((_, j) => j !== i) })} aria-label="Remover campo"><Trash2 className="h-4 w-4" /></Button>
                  </div>
                </div>
                {x.type === "select" && (
                  <Input className="mt-2" placeholder="Opções separadas por vírgulas" value={x.options.join(", ")}
                    onChange={(e) => setField(i, { options: e.target.value.split(",").map((o) => o.trimStart()) })} />
                )}
              </div>
            ))}
          </div>
          <p className="mt-1.5 text-xs text-muted">
            Chaves reconhecidas: {KNOWN_KEYS.join(", ")}. Os restantes campos são acrescentados à mensagem da lead.
            {dupKey && <span className="block text-red-600">Chave repetida: {dupKey}</span>}
            {!hasContact && <span className="block text-red-600">Inclua um campo de email ou telefone.</span>}
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Texto do botão"><Input value={f.submit_label} onChange={(e) => setF({ ...f, submit_label: e.target.value })} /></Field>
          <Field label="Redirecionar após envio (opcional)" hint="URL http(s) de uma página de agradecimento."><Input value={f.redirect_url ?? ""} placeholder="https://" onChange={(e) => setF({ ...f, redirect_url: e.target.value })} /></Field>
          <Field label="Mensagem de sucesso" className="sm:col-span-2"><Input value={f.success_message} onChange={(e) => setF({ ...f, success_message: e.target.value })} /></Field>
          <Field label="Texto do consentimento (RGPD)" className="sm:col-span-2"><Textarea rows={2} value={f.consent_text ?? ""} onChange={(e) => setF({ ...f, consent_text: e.target.value })} /></Field>
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.consent_required} onChange={(e) => setF({ ...f, consent_required: e.target.checked })} />
            Consentimento obrigatório para enviar
          </label>
          <Field label="Domínios autorizados" hint="Sites onde o formulário pode ser incorporado (ex.: cliente.pt). Vazio = qualquer site." className="sm:col-span-2">
            <Input value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="cliente.pt, loja.cliente.pt" />
          </Field>
          <Field label="Funil de destino">
            <Select value={f.pipeline_id} onChange={(e) => { const p = pipelines?.find((x) => x.id === e.target.value); setF({ ...f, pipeline_id: e.target.value, stage_id: p?.stages[0]?.id ?? "" }); }}>
              {pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label="Coluna de destino">
            <Select value={f.stage_id} onChange={(e) => setF({ ...f, stage_id: e.target.value })}>
              {pipeline?.stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
          <Field label="Tags automáticas (vírgulas)"><Input value={tags} onChange={(e) => setTags(e.target.value)} /></Field>
          <label className="flex items-center gap-2 self-end pb-2 text-sm">
            <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Formulário ativo
          </label>
          <div className="sm:col-span-2">
            <div className="mb-1.5 text-xs font-medium text-muted">Atribuir comerciais (rotativo)</div>
            <div className="flex flex-wrap gap-2">
              {facets?.owners.length ? facets.owners.map((o) => (
                <label key={o.id} className="flex items-center gap-1.5 rounded-lg border px-2 py-1 text-sm">
                  <input type="checkbox" className="accent-[#FF6600]" checked={f.assign_owner_ids.includes(o.id)}
                    onChange={() => setF({ ...f, assign_owner_ids: f.assign_owner_ids.includes(o.id) ? f.assign_owner_ids.filter((x) => x !== o.id) : [...f.assign_owner_ids, o.id] })} />
                  {o.name}
                </label>
              )) : <span className="text-sm text-muted">Sem comerciais nesta empresa.</span>}
            </div>
          </div>
        </div>
      </div>
    </Dialog>
  );
}

function EmbedDialog({ form, onClose }: { form: LeadForm | null; onClose: () => void }) {
  if (!form) return null;
  const code = (label: string, value: string, hint?: string) => (
    <div>
      <div className="mb-1 flex items-center justify-between text-xs font-medium text-muted">
        <span>{label}</span>
        <Button size="sm" variant="ghost" onClick={() => copyText(value)}><Copy className="h-3.5 w-3.5" /> Copiar</Button>
      </div>
      <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg surface-2 p-2 text-xs">{value}</pre>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} wide title={`Incorporar: ${form.name}`}
      description="Cole um destes códigos no site do cliente (página, Elementor, GTM…). As UTMs, gclid/fbclid e o visitante do tracking DX são passados automaticamente.">
      <div className="space-y-3">
        {code("Script (recomendado — ajusta a altura e lê o tracking DX)", form.embed_code)}
        {code("Iframe simples", form.iframe_code)}
        {code("Página direta", form.page_url, "O endereço público depende de PUBLIC_BASE_URL. Enquanto o DX-CRM corre só neste computador (localhost), o formulário só funciona aqui; para o usar nos websites, publique o CRM com HTTPS (ver docs/publicacao.md).")}
        <div>
          <div className="mb-1 text-xs font-medium text-muted">Pré-visualização</div>
          {form.is_active ? (
            <>
              <iframe title={`Pré-visualização ${form.name}`} src={`/api/v1/public/forms/${form.public_key}?utm_source=dx-crm&utm_medium=preview`}
                className="h-[520px] w-full rounded-lg border bg-white" />
              <p className="mt-1 text-xs text-muted">Atenção: enviar esta pré-visualização cria uma lead real neste CRM (com origem «dx-crm / preview»).</p>
            </>
          ) : <p className="text-sm text-muted">Ative o formulário para o pré-visualizar.</p>}
        </div>
      </div>
    </Dialog>
  );
}

function FormsInner() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const [dlg, setDlg] = useState<{ open: boolean; form: LeadForm | null }>({ open: false, form: null });
  const [embed, setEmbed] = useState<LeadForm | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ["forms", tenantId], queryFn: () => api<LeadForm[]>("/forms") });
  const toggle = useMutation({
    mutationFn: (f: LeadForm) => api(`/forms/${f.id}`, { method: "PUT", body: toBody({ ...f, is_active: !f.is_active }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["forms"] }),
    onError: (e: ApiError) => toast.error(e.message),
  });
  const dup = useMutation({
    mutationFn: (f: LeadForm) => api(`/forms/${f.id}/duplicate`, { method: "POST" }),
    onSuccess: () => { toast.success("Cópia criada (inativa)."); qc.invalidateQueries({ queryKey: ["forms"] }); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div>
      <PageHeader title="Formulários" subtitle="Formulários de captação alojados no DX-CRM, com UTMs, consentimento e anti-spam."
        actions={<Button onClick={() => setDlg({ open: true, form: null })}><Plus className="h-4 w-4" /> Novo formulário</Button>} />
      {isLoading ? <Spinner /> : !data?.length ? (
        <Card><Empty title="Sem formulários" icon={<ClipboardList className="h-8 w-8" />}>Crie um formulário e incorpore-o no site do cliente.</Empty></Card>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {data.map((f) => (
            <Card key={f.id} className="p-4">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold">{f.name}</div>
                  <div className="truncate text-sm text-muted">{f.title}</div>
                </div>
                {f.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
                <Badge className={f.is_active ? "bg-emerald-500/15 text-emerald-700" : ""}>{f.is_active ? "Ativo" : "Inativo"}</Badge>
              </div>
              <div className="mt-2 text-sm text-muted">
                {f.fields.length} campos · {fmtNum(f.submissions)} envios{f.last_submission_at ? ` · último a ${fmtDateTime(f.last_submission_at)}` : ""}
                {f.allowed_domains.length > 0 && <div className="truncate">Domínios: {f.allowed_domains.join(", ")}</div>}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => setEmbed(f)}><Code2 className="h-4 w-4" /> Código e pré-visualização</Button>
                <Button size="sm" variant="ghost" onClick={() => setDlg({ open: true, form: f })}><Pencil className="h-4 w-4" /> Editar</Button>
                <Button size="sm" variant="ghost" loading={dup.isPending && dup.variables?.id === f.id} onClick={() => dup.mutate(f)}><CopyPlus className="h-4 w-4" /> Duplicar</Button>
                <Button size="sm" variant="ghost" loading={toggle.isPending && toggle.variables?.id === f.id} onClick={() => toggle.mutate(f)}><Power className="h-4 w-4" /> {f.is_active ? "Desativar" : "Ativar"}</Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      <FormBuilder open={dlg.open} onOpenChange={(o) => setDlg({ ...dlg, open: o })} form={dlg.form} />
      <EmbedDialog form={embed} onClose={() => setEmbed(null)} />
    </div>
  );
}

export default function FormsPage() {
  return <RequireTenant><FormsInner /></RequireTenant>;
}
