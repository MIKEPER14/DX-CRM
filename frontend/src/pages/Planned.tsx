import { useParams } from "react-router";
import { Construction } from "lucide-react";
import { Card, PageHeader } from "@/components/ui";
import { PLANNED } from "@/components/layout/nav";

const PHASES: Record<number, string> = {
  2: "Gestão de leads, contactos, empresas e campos personalizados",
  3: "Dashboard comercial, indicadores, gráficos, filtros e relatórios",
  5: "Google Analytics, Google Ads, Meta Ads, Search Console e Google Business Profile",
  6: "WhatsApp, Facebook Messenger, Instagram, Email e central de comunicação",
  7: "Infinity Response, newsletters e restantes integrações",
  8: "Automações comerciais e workflows visuais",
  9: "Inteligência Artificial local e Business Intelligence",
  10: "Segurança, otimização, testes, documentação e preparação para produção",
};

export default function PlannedPage() {
  const { module = "" } = useParams();
  const info = PLANNED[module];
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title={info?.label ?? "Módulo"} />
      <Card className="p-8 text-center">
        <Construction className="mx-auto h-10 w-10 text-brand" />
        <h2 className="mt-4 text-lg font-semibold">Módulo ainda não disponível</h2>
        <p className="mt-2 text-sm text-muted">
          Este módulo está planeado para a <strong>Fase {info?.phase}</strong>
          {info?.phase && PHASES[info.phase] ? ` (${PHASES[info.phase]})` : ""}. Ainda não tem funcionalidades
          ativas, por isso não apresentamos botões nem dados nesta página.
        </p>
        <p className="mt-3 text-xs text-muted">O plano completo está em PLAN.md e o progresso em TASKS.md.</p>
      </Card>
    </div>
  );
}
