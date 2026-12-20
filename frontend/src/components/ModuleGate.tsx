import type { ReactNode } from "react";
import { Lock } from "lucide-react";
import { Card, PageHeader } from "@/components/ui";
import { useSession } from "@/state/session";

/** Nomes dos módulos dos planos comerciais (iguais aos de backend/app/services/modules.py). */
export const MODULE_NAMES: Record<string, string> = {
  crm: "Núcleo CRM",
  tarefas: "Tarefas e calendário",
  propostas: "Propostas e vendas",
  captacao: "Captação de leads",
  comunicacoes: "Caixa de entrada omnicanal",
  marketing: "Marketing digital",
  conversoes: "Conversões offline",
  newsletters: "Newsletters",
  relatorios: "Relatórios e BI",
  automacoes: "Automações e workflows",
  ia: "Inteligência Artificial local",
  agentes: "Agentes de IA (Rafael)",
  infinity: "Integração Infinity Response",
};

/** Mostra a página só se o módulo estiver incluído no plano da empresa ativa (o backend também o garante). */
export function ModuleGate({ module, children }: { module: string; children: ReactNode }) {
  const { hasModule, tenant, isStaff } = useSession();
  if (hasModule(module)) return <>{children}</>;
  const name = MODULE_NAMES[module] ?? module;
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title={name} />
      <Card className="p-8 text-center">
        <Lock className="mx-auto h-10 w-10 text-muted" />
        <h2 className="mt-4 text-lg font-semibold">Módulo não incluído no plano</h2>
        <p className="mt-2 text-sm text-muted">
          O módulo <strong>{name}</strong> não faz parte do plano contratado{tenant ? <> por <strong>{tenant.name}</strong></> : null}.
          {isStaff
            ? " O Super Administrador pode ativá-lo em Administração › Clientes."
            : " Para o ativar, contacte a Digital Xperience."}
        </p>
      </Card>
    </div>
  );
}
