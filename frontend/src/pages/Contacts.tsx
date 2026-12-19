import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { Contact as ContactIcon, Upload } from "lucide-react";
import { Badge, Button, Card, Empty, Input, PageHeader, Spinner } from "@/components/ui";
import { ExportMenu } from "@/components/io/ExportMenu";
import { ImportDialog } from "@/components/io/ImportDialog";
import { Pagination } from "@/components/Pagination";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { api } from "@/lib/api";
import { SOURCE_LABELS, fmtDate, label } from "@/lib/format";
import type { Contact, Paged } from "@/lib/types";
import { useSession } from "@/state/session";

export default function ContactsPage() {
  const { tenantId, canWrite } = useSession();
  const [importing, setImporting] = useState(false);
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => {
    const t = setTimeout(() => {
      setDebounced(search);
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [search]);
  const drawer = params.get("ficha");
  const { data, isLoading } = useQuery({
    queryKey: ["contacts", tenantId, debounced, page],
    queryFn: () => api<Paged<Contact>>("/contacts", { query: { search: debounced, page, page_size: 25 } }),
    placeholderData: keepPreviousData,
  });
  return (
    <div>
      <PageHeader
        title="Contactos"
        subtitle="Pessoas únicas, deduplicadas por email e telefone. Uma pessoa pode ter várias leads e oportunidades."
        actions={
          canWrite && tenantId ? (
            <>
              <ExportMenu path="/export/contacts" query={{ search: debounced || undefined }} />
              <Button onClick={() => setImporting(true)}><Upload className="h-4 w-4" /> Importar</Button>
            </>
          ) : undefined
        }
      />
      <Input placeholder="Pesquisar nome, email, telefone, empresa…" value={search} onChange={(e) => setSearch(e.target.value)} className="mb-3 h-9 w-80" />
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="p-8"><Spinner /></div>
        ) : !data?.items.length ? (
          <Empty title="Sem contactos" icon={<ContactIcon className="h-8 w-8" />} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr>
                  <th className="px-3 py-2">Nome</th>
                  <th className="px-3 py-2">Email</th>
                  <th className="px-3 py-2">Telefone</th>
                  <th className="px-3 py-2">Empresa</th>
                  <th className="px-3 py-2">Localização</th>
                  <th className="px-3 py-2">Primeira origem</th>
                  <th className="px-3 py-2">Consentimento</th>
                  <th className="px-3 py-2">Criado</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((c) => (
                  <tr key={c.id} onClick={() => setParams({ ficha: c.id })} className="cursor-pointer border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                    <td className="px-3 py-2 font-medium">{c.full_name}</td>
                    <td className="px-3 py-2 text-xs">{c.email ?? "—"}</td>
                    <td className="px-3 py-2 text-xs">{c.phone ?? "—"}</td>
                    <td className="px-3 py-2">{c.company_name ?? "—"}</td>
                    <td className="px-3 py-2">{c.location ?? "—"}</td>
                    <td className="px-3 py-2">{label(SOURCE_LABELS, c.first_source)}</td>
                    <td className="px-3 py-2">
                      {c.consent_marketing === null ? <span className="text-muted">—</span> : <Badge className={c.consent_marketing ? "bg-green-100 text-green-700" : "bg-red-100 text-red-700"}>{c.consent_marketing ? "Sim" : "Não"}</Badge>}
                    </td>
                    <td className="px-3 py-2 text-xs">{fmtDate(c.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination page={page} pageSize={25} total={data.total} onPage={setPage} />}
      </Card>
      <ContactDrawer contactId={drawer} onClose={() => setParams({})} />
      <ImportDialog open={importing} onOpenChange={setImporting} />
    </div>
  );
}
