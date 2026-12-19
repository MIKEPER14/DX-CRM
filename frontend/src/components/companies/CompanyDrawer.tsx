import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { Building2, Globe, Mail, Phone, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Badge, Button, Drawer, Empty, Field, Input, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { CustomFieldsForm, editableValues, fieldErrors } from "@/components/custom/CustomFieldsForm";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtEUR } from "@/lib/format";
import { useFacets } from "@/lib/hooks";
import type { Company, Contact, CustomField, CustomValues, Opportunity } from "@/lib/types";
import { useSession } from "@/state/session";
import { DocumentsPanel } from "@/components/documents/DocumentsPanel";

interface CompanyFicha {
  company: Company;
  fields: CustomField[];
  contacts: Contact[];
  opportunities: (Opportunity & { stage_name: string })[];
}
type TabKey = "geral" | "contactos" | "oportunidades" | "documentos";

export const COMPANY_SIZES = ["1-9", "10-49", "50-249", "250+"];

const TEXT_FIELDS: { key: keyof Company; label: string; type?: string }[] = [
  { key: "name", label: "Nome da empresa *" },
  { key: "nif", label: "NIF / NIPC" },
  { key: "website", label: "Website", type: "url" },
  { key: "email", label: "Email geral", type: "email" },
  { key: "phone", label: "Telefone" },
  { key: "sector", label: "Setor de atividade" },
  { key: "location", label: "Localização" },
  { key: "postal_code", label: "Código postal" },
];

export function companyBody(form: Partial<Company>) {
  const body: Record<string, unknown> = {};
  for (const { key } of TEXT_FIELDS) body[key] = ((form[key] as string) ?? "").trim() || null;
  body.name = (form.name ?? "").trim();
  body.size = form.size || null;
  body.owner_id = form.owner_id || null;
  body.notes = form.notes || null;
  body.tags = form.tags ?? [];
  return body;
}

export function CompanyFormFields({ form, setForm, disabled }: { form: Partial<Company>; setForm: (f: Partial<Company>) => void; disabled?: boolean }) {
  const { data: facets } = useFacets();
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {TEXT_FIELDS.map(({ key, label, type }) => (
        <Field key={key} label={label}>
          <Input type={type ?? "text"} value={(form[key] as string) ?? ""} disabled={disabled} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
        </Field>
      ))}
      <Field label="Dimensão (colaboradores)">
        <Select value={form.size ?? ""} disabled={disabled} onChange={(e) => setForm({ ...form, size: e.target.value || null })}>
          <option value="">—</option>
          {COMPANY_SIZES.map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
      </Field>
      <Field label="Responsável">
        <Select value={form.owner_id ?? ""} disabled={disabled} onChange={(e) => setForm({ ...form, owner_id: e.target.value || null })}>
          <option value="">Sem responsável</option>
          {facets?.owners.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
        </Select>
      </Field>
      <Field label="Tags (separadas por vírgulas)" className="sm:col-span-2">
        <Input value={(form.tags ?? []).join(", ")} disabled={disabled} onChange={(e) => setForm({ ...form, tags: e.target.value.split(",").map((t) => t.trim()).filter(Boolean) })} />
      </Field>
    </div>
  );
}

export function CompanyDrawer({ companyId, onClose }: { companyId: string | null; onClose: () => void }) {
  const { canWrite, isAdmin } = useSession();
  const qc = useQueryClient();
  const [tab, setTab] = useState<TabKey>("geral");
  const { data, isLoading, refetch } = useQuery({
    queryKey: ["company", companyId],
    queryFn: () => api<CompanyFicha>(`/companies/${companyId}`),
    enabled: !!companyId,
  });
  const [form, setForm] = useState<Partial<Company>>({});
  const [custom, setCustom] = useState<CustomValues>({});
  const [errors, setErrors] = useState<Record<string, string>>();
  useEffect(() => {
    if (data) {
      setForm(data.company);
      setCustom(data.company.custom ?? {});
      setErrors(undefined);
    }
  }, [data]);
  useEffect(() => setTab("geral"), [companyId]);

  const save = useMutation({
    mutationFn: () =>
      api(`/companies/${companyId}`, { method: "PATCH", body: { ...companyBody(form), custom: editableValues(data?.fields ?? [], custom) } }),
    onSuccess: () => {
      toast.success("Empresa guardada.");
      setErrors(undefined);
      refetch();
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (e: ApiError) => {
      toast.error(e.message);
      setErrors(fieldErrors(e.detail));
    },
  });
  const remove = useMutation({
    mutationFn: () => api(`/companies/${companyId}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Empresa eliminada.");
      qc.invalidateQueries({ queryKey: ["companies"] });
      onClose();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });

  const c = data?.company;
  return (
    <Drawer open={!!companyId} onOpenChange={(o) => !o && onClose()} title="Ficha da empresa">
      {isLoading || !data || !c ? (
        <div className="flex flex-1 items-center justify-center"><Spinner /></div>
      ) : (
        <>
          <div className="border-b px-5 pb-0 pt-5">
            <div className="flex items-center gap-3 pr-8">
              <Avatar name={c.name} className="h-12 w-12 rounded-xl text-base" />
              <div className="min-w-0">
                <h2 className="truncate text-lg font-semibold">{c.name}</h2>
                <div className="flex flex-wrap gap-x-3 text-sm text-muted">
                  {c.sector && <span>{c.sector}</span>}
                  {c.website && <a href={c.website} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 hover:text-brand"><Globe className="h-3.5 w-3.5" />{c.website.replace(/^https?:\/\//, "")}</a>}
                  {c.email && <a href={`mailto:${c.email}`} className="flex items-center gap-1 hover:text-brand"><Mail className="h-3.5 w-3.5" />{c.email}</a>}
                  {c.phone && <a href={`tel:${c.phone}`} className="flex items-center gap-1 hover:text-brand"><Phone className="h-3.5 w-3.5" />{c.phone}</a>}
                </div>
              </div>
              {c.is_demo && <Badge className="ml-auto bg-brand/15 text-brand-600">DEMO</Badge>}
            </div>
            <div className="mt-3 grid grid-cols-3 gap-2 text-center text-sm">
              <div className="rounded-xl surface-2 p-2"><div className="text-xs text-muted">Contactos</div><b>{c.contacts_count ?? 0}</b></div>
              <div className="rounded-xl surface-2 p-2"><div className="text-xs text-muted">Pipeline aberto</div><b>{fmtEUR(c.open_value)}</b></div>
              <div className="rounded-xl surface-2 p-2"><div className="text-xs text-muted">Vendas ganhas</div><b>{fmtEUR(c.won_value)}</b></div>
            </div>
            <div className="mt-3">
              <Tabs<TabKey>
                value={tab}
                onChange={setTab}
                tabs={[
                  { key: "geral", label: "Informação Geral" },
                  { key: "contactos", label: "Contactos", count: data.contacts.length },
                  { key: "oportunidades", label: "Oportunidades", count: data.opportunities.length },
                  { key: "documentos", label: "Documentos" },
                ]}
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto p-5">
            {tab === "geral" && (
              <div className="space-y-4">
                <CompanyFormFields form={form} setForm={setForm} disabled={!canWrite} />
                {data.fields.some((f) => !f.hidden) && (
                  <div className="border-t pt-3">
                    <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Campos personalizados</div>
                    <CustomFieldsForm fields={data.fields} values={custom} errors={errors} disabled={!canWrite} docTarget={{ company_id: c.id }} onChange={(k, v) => setCustom({ ...custom, [k]: v })} />
                  </div>
                )}
                <Field label="Notas internas"><Textarea rows={4} value={form.notes ?? ""} disabled={!canWrite} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
                <div className="text-xs text-muted">Criada a {fmtDate(c.created_at)}</div>
                <div className="flex flex-wrap justify-between gap-2">
                  {isAdmin ? (
                    <Button variant="ghost" className="text-red-600" disabled={data.contacts.length > 0} title={data.contacts.length ? "Desassocie primeiro os contactos" : undefined}
                      onClick={() => window.confirm(`Eliminar a empresa "${c.name}"? Os contactos não são afetados.`) && remove.mutate()}>
                      <Trash2 className="h-4 w-4" /> Eliminar empresa
                    </Button>
                  ) : <span />}
                  {canWrite && <Button loading={save.isPending} disabled={!form.name?.trim()} onClick={() => save.mutate()}><Save className="h-4 w-4" /> Guardar empresa</Button>}
                </div>
                {isAdmin && data.contacts.length > 0 && <p className="text-right text-xs text-muted">Só é possível eliminar uma empresa sem contactos associados.</p>}
              </div>
            )}
            {tab === "contactos" && (
              data.contacts.length === 0 ? (
                <Empty title="Sem contactos associados" icon={<Building2 className="h-8 w-8" />}>
                  Associe contactos a esta empresa na ficha de cada contacto (campo Empresa).
                </Empty>
              ) : (
                <ul className="divide-y rounded-xl border">
                  {data.contacts.map((x) => (
                    <li key={x.id}>
                      <Link to={`/contactos?ficha=${x.id}`} className="flex items-center gap-3 px-3 py-2 hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                        <Avatar name={x.full_name} />
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-sm font-medium">{x.full_name}</div>
                          <div className="truncate text-xs text-muted">{[x.email, x.phone].filter(Boolean).join(" · ") || "—"}</div>
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )
            )}
            {tab === "documentos" && <DocumentsPanel target={{ company_id: c.id }} query={{ company_id: c.id }} />}
            {tab === "oportunidades" && (
              data.opportunities.length === 0 ? (
                <Empty title="Sem oportunidades" />
              ) : (
                <div className="overflow-hidden rounded-xl border">
                  <table className="w-full text-sm">
                    <thead className="surface-2 text-left text-xs text-muted">
                      <tr><th className="px-3 py-2">Oportunidade</th><th className="px-3 py-2">Contacto</th><th className="px-3 py-2">Fase</th><th className="px-3 py-2 text-right">Valor</th></tr>
                    </thead>
                    <tbody>
                      {data.opportunities.map((o) => (
                        <tr key={o.id} className="border-t">
                          <td className="px-3 py-2">{o.title}</td>
                          <td className="px-3 py-2">{o.contact_name}</td>
                          <td className="px-3 py-2">
                            <Badge className={o.status === "won" ? "bg-green-100 text-green-700" : o.status === "lost" ? "bg-red-100 text-red-700" : ""}>{o.stage_name}</Badge>
                          </td>
                          <td className="px-3 py-2 text-right">{fmtEUR(o.value)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </div>
        </>
      )}
    </Drawer>
  );
}
