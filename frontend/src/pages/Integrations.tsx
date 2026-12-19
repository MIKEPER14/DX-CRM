import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Badge, Card, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/state/session";

interface Integration {
  key: string;
  name: string;
  category: string;
  phase: number;
  status: "available" | "pending" | "planned";
  description: string;
}

export default function IntegrationsPage() {
  const { isAdmin } = useSession();
  const { data, isLoading } = useQuery({ queryKey: ["integrations"], queryFn: () => api<Integration[]>("/integrations") });
  return (
    <div>
      <PageHeader title="Centro de integrações" subtitle="Estado real de cada conector. Os conectores que dependem de credenciais externas ficam pendentes até serem configurados." />
      {isLoading ? (
        <Spinner />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data?.map((i) => (
            <Card key={i.key} className="flex flex-col p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs text-muted">{i.category}</div>
                  <h3 className="font-semibold">{i.name}</h3>
                </div>
                {i.status === "available" ? (
                  <Badge className="bg-green-100 text-green-700 dark:bg-green-500/15 dark:text-green-300">Disponível</Badge>
                ) : i.status === "pending" ? (
                  <Badge className="bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300">Pendente · requer credenciais</Badge>
                ) : (
                  <Badge>Não configurada · Fase {i.phase}</Badge>
                )}
              </div>
              <p className="mt-2 flex-1 text-sm text-muted">{i.description}</p>
              {i.status === "available" && isAdmin && (i.key === "webhooks" || i.key === "rafael") && (
                <Link to="/webhooks" className="mt-3 text-sm font-medium text-brand hover:underline">Configurar webhooks →</Link>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
