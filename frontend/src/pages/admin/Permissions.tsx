import { useQuery } from "@tanstack/react-query";
import { Check, Minus } from "lucide-react";
import { Link } from "react-router";
import { Card, Empty, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";

interface Matrix {
  roles: { key: string; label: string }[];
  rows: { group: string; label: string; note: string; roles: string[] }[];
}

export default function PermissionsPage() {
  const { data, isLoading, error } = useQuery({ queryKey: ["permissions"], queryFn: () => api<Matrix>("/admin/permissions", { tenant: null }), retry: false });
  if (error) return <Card className="mx-auto max-w-xl"><Empty title="Sem acesso">{(error as Error).message}</Empty></Card>;
  if (isLoading || !data) return <Spinner />;
  let lastGroup = "";
  return (
    <div className="space-y-4">
      <PageHeader title="Permissões" subtitle="O que cada perfil pode fazer. As regras são aplicadas no servidor e pela base de dados, não apenas na interface." />
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="surface-2 text-left text-xs text-muted">
            <tr>
              <th className="px-3 py-2">Permissão</th>
              {data.roles.map((r) => <th key={r.key} className="px-3 py-2 text-center">{r.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => {
              const header = row.group !== lastGroup;
              lastGroup = row.group;
              return [
                header && <tr key={`g-${row.group}`} className="border-t"><td colSpan={data.roles.length + 1} className="px-3 pb-1 pt-3 text-xs font-semibold uppercase tracking-wide text-muted">{row.group}</td></tr>,
                <tr key={row.label} className="border-t">
                  <td className="px-3 py-2">{row.label}{row.note && <div className="text-xs text-muted">{row.note}</div>}</td>
                  {data.roles.map((r) => (
                    <td key={r.key} className="px-3 py-2 text-center">
                      {row.roles.includes(r.key) ? <Check className="mx-auto h-4 w-4 text-emerald-600" aria-label="Sim" /> : <Minus className="mx-auto h-4 w-4 text-muted" aria-label="Não" />}
                    </td>
                  ))}
                </tr>,
              ];
            })}
          </tbody>
        </table>
      </Card>
      <Card className="p-5 text-sm text-muted">
        O perfil de cada pessoa define-se em <Link to="/admin/utilizadores" className="text-brand hover:underline">Utilizadores</Link>. As permissões por funil
        (quem vê e move cartões em cada Kanban) definem-se nas definições de cada funil. Os módulos disponíveis para cada cliente dependem do plano
        contratado (<Link to="/admin/clientes" className="text-brand hover:underline">Clientes</Link>).
      </Card>
    </div>
  );
}
