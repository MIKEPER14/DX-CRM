import type { ReactNode } from "react";
import { Building2 } from "lucide-react";
import { Card, Empty } from "@/components/ui";
import { useSession } from "@/state/session";

/** Páginas que operam sobre uma única empresa pedem que seja escolhida primeiro. */
export function RequireTenant({ children }: { children: ReactNode }) {
  const { tenantId, me, setTenantId } = useSession();
  if (tenantId) return <>{children}</>;
  return (
    <Card className="mx-auto max-w-xl">
      <Empty title="Escolha uma empresa" icon={<Building2 className="h-8 w-8" />}>
        Esta área funciona por empresa. Selecione o cliente no seletor do topo ou aqui:
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {me?.tenants.map((t) => (
            <button key={t.id} onClick={() => setTenantId(t.id)} className="rounded-lg border px-3 py-1.5 text-sm hover:border-brand">
              {t.name}
            </button>
          ))}
        </div>
      </Empty>
    </Card>
  );
}
