import { Bot } from "lucide-react";
import { Link } from "react-router";
import { Card } from "@/components/ui";
import LeadsPage from "./Leads";
import { useSession } from "@/state/session";

export default function RafaelPage() {
  const { isAdmin } = useSession();
  return (
    <div className="space-y-4">
      <Card className="flex items-start gap-4 p-5">
        <div className="rounded-xl bg-brand/10 p-3 text-brand"><Bot className="h-6 w-6" /></div>
        <div className="text-sm">
          <h2 className="font-semibold">Integração com o agente Rafael</h2>
          <p className="mt-1 text-muted">
            O Rafael é um projeto independente e liga-se ao DX-CRM apenas por webhook, sem acesso direto à base de dados.
            Crie um webhook do tipo <b>Rafael IA</b>{isAdmin ? <> em <Link to="/webhooks" className="text-brand underline">Webhooks</Link></> : " (pedido ao administrador)"} e configure o URL e o token no Rafael.
            Os campos de qualificação (business_area, need, budget_eur, lead_score, commercial_summary, conversation_id…) ficam na ficha da lead, separador Inteligência Artificial.
            As ações do Rafael sobre o CRM (mover cartões, criar tarefas, pausar respostas quando um comercial assume) estão planeadas para a Fase 4.
          </p>
        </div>
      </Card>
      <LeadsPage agent="rafael" title="Leads qualificadas pelo Rafael" subtitle="Entradas recebidas através do agente Rafael." />
    </div>
  );
}
