import { useQuery } from "@tanstack/react-query";
import { RequireTenant } from "@/components/RequireTenant";
import { Card, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import type { RunT } from "@/lib/workflows";
import { useSession } from "@/state/session";
import { RunList, Templates, WorkflowTable } from "./Workflows";

export default function FollowUpsPage() {
  const { tenantId } = useSession();
  const waiting = useQuery({
    queryKey: ["wf-runs-all", tenantId, "waiting"],
    queryFn: () => api<RunT[]>("/workflows/runs", { query: { status: "waiting", limit: 100 } }),
    refetchInterval: 30000,
  });
  return (
    <div className="space-y-4">
      <PageHeader
        title="Follow-ups"
        subtitle="Seguimento automático de leads sem resposta e reativação de negócios. Os envios só saem em modo de produção e com consentimento."
      />
      <RequireTenant>
        <WorkflowTable category="follow_up" emptyHint="Use um dos modelos abaixo (ex.: «Sem resposta há 48 horas»)." />
        <div>
          <h3 className="mb-2 font-semibold">Follow-ups agendados (em espera)</h3>
          <Card className="p-4">
            <RunList runs={waiting.data ?? []} loading={waiting.isLoading} showWorkflow />
          </Card>
        </div>
        <div>
          <h3 className="mb-2 font-semibold">Modelos de follow-up</h3>
          <Templates only={["follow_up_48h", "negocio_perdido_reativar"]} />
        </div>
      </RequireTenant>
    </div>
  );
}
