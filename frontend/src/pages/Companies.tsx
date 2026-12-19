import { useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { Building2, Plus } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { Pagination } from "@/components/Pagination";
import { RequireTenant } from "@/components/RequireTenant";
import { CompanyDrawer, CompanyFormFields, companyBody } from "@/components/companies/CompanyDrawer";
import { CustomFieldsForm, editableValues, fieldErrors } from "@/components/custom/CustomFieldsForm";
import { ExportMenu } from "@/components/io/ExportMenu";
import { api, ApiError } from "@/lib/api";
import { fmtEUR, fmtNum } from "@/lib/format";
import { useCustomFields } from "@/lib/hooks";
import type { Company, CustomValues, Paged } from "@/lib/types";
import { useSession } from "@/state/session";

function NewCompanyDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: (id: string) => void }) {
  const qc = useQueryClient();
  const { data: fields } = useCustomFields("company");
  const [form, setForm] = useState<Partial<Company>>({});
  const [custom, setCustom] = useState<CustomValues>({});
  const [errors, setErrors] = useState<Record<string, string>>();
  useEffect(() => {
    if (open) {
      setForm({});
      setCustom({});
      setErrors(undefined);
    }
  }, [open]);
  const create = useMutation({
    mutationFn: () => api<Company>("/companies", { method: "POST", body: { ...companyBody(form), custom: editableValues(fields ?? [], custom) } }),
    onSuccess: (c) => {
      toast.success("Empresa criada.");
      qc.invalidateQueries({ queryKey: ["companies"] });
      onOpenChange(false);
      onCreated(c.id);
    },
    onError: (e: ApiError) => {
      toast.error(e.message);
      setErrors(fieldErrors(e.detail));
    },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title="Nova empresa" description="Conta B2B à qual pode associar contactos e oportunidades."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button><Button loading={create.isPending} disabled={!form.name?.trim()} onClick={() => create.mutate()}>Criar empresa</Button></>}>
      <div className="space-y-4">
        <CompanyFormFields form={form} setForm={setForm} />
        {fields && <CustomFieldsForm fields={fields} values={custom} errors={errors} onChange={(k, v) => setCustom({ ...custom, [k]: v })} />}
      </div>
    </Dialog>
  );
}

function CompaniesInner() {
  const { tenantId, canWrite } = useSession();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [sector, setSector] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => {
      setDebounced(search);
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [search]);
  const { data, isLoading } = useQuery({
    queryKey: ["companies", tenantId, debounced, sector, page],
    queryFn: () => api<Paged<Company>>("/companies", { query: { search: debounced, sector, page, page_size: 25 } }),
    placeholderData: keepPreviousData,
  });
  const { data: facets } = useQuery({
    queryKey: ["companies", "facets", tenantId],
    queryFn: () => api<{ sectors: string[] }>("/companies/facets"),
  });
  const drawer = params.get("ficha");

  return (
    <div>
      <PageHeader
        title="Empresas"
        subtitle="Contas B2B: agrupam os contactos da mesma organização e as respetivas oportunidades."
        actions={
          <>
            {canWrite && <ExportMenu path="/export/companies" query={{ search: debounced || undefined }} />}
            {canWrite && <Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> Nova empresa</Button>}
          </>
        }
      />
      <div className="mb-3 flex flex-wrap gap-2">
        <Input placeholder="Pesquisar nome, NIF, email, website…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-9 w-80" />
        {!!facets?.sectors.length && (
          <Select value={sector} onChange={(e) => { setSector(e.target.value); setPage(1); }} className="h-9 w-auto max-w-60" aria-label="Setor">
            <option value="">Todos os setores</option>
            {facets.sectors.map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        )}
      </div>
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="p-8"><Spinner /></div>
        ) : !data?.items.length ? (
          <Empty title="Sem empresas" icon={<Building2 className="h-8 w-8" />}>
            As empresas são criadas aqui ou automaticamente quando uma lead indica o nome da empresa.
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr>
                  <th className="px-3 py-2">Empresa</th>
                  <th className="px-3 py-2">Setor</th>
                  <th className="px-3 py-2">Localização</th>
                  <th className="px-3 py-2">Responsável</th>
                  <th className="px-3 py-2 text-right">Contactos</th>
                  <th className="px-3 py-2 text-right">Oport. abertas</th>
                  <th className="px-3 py-2 text-right">Pipeline aberto</th>
                  <th className="px-3 py-2 text-right">Vendas ganhas</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((c) => (
                  <tr key={c.id} onClick={() => setParams({ ficha: c.id })} className="cursor-pointer border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                    <td className="px-3 py-2">
                      <div className="font-medium">{c.name} {c.is_demo && <Badge className="ml-1 bg-brand/15 text-brand-600">DEMO</Badge>}</div>
                      {c.nif && <div className="text-xs text-muted">NIF {c.nif}</div>}
                    </td>
                    <td className="px-3 py-2">{c.sector ?? "—"}</td>
                    <td className="px-3 py-2">{c.location ?? "—"}</td>
                    <td className="px-3 py-2">{c.owner_name ?? "—"}</td>
                    <td className="px-3 py-2 text-right">{fmtNum(c.contacts_count)}</td>
                    <td className="px-3 py-2 text-right">{fmtNum(c.open_opportunities)}</td>
                    <td className="px-3 py-2 text-right">{fmtEUR(c.open_value)}</td>
                    <td className="px-3 py-2 text-right">{fmtEUR(c.won_value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination page={page} pageSize={25} total={data.total} onPage={setPage} />}
      </Card>
      <CompanyDrawer companyId={drawer} onClose={() => setParams({})} />
      <NewCompanyDialog open={creating} onOpenChange={setCreating} onCreated={(id) => setParams({ ficha: id })} />
    </div>
  );
}

export default function CompaniesPage() {
  return (
    <RequireTenant>
      <CompaniesInner />
    </RequireTenant>
  );
}
