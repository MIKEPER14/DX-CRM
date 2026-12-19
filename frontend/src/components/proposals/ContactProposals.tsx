import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, Plus } from "lucide-react";
import { Button, Empty, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import type { Proposal, ProposalList } from "@/lib/types";
import { useSession } from "@/state/session";
import { ProposalDialog, ProposalTable } from "./ProposalDialog";

export function ContactProposals({ contactId, opportunities }: { contactId: string; opportunities: { id: string; title: string; status: string }[] }) {
  const { canWrite } = useSession();
  const { data, isLoading } = useQuery({
    queryKey: ["proposals", "contact", contactId],
    queryFn: () => api<ProposalList>("/proposals", { query: { contact_id: contactId, page_size: 100 } }),
  });
  const [dlg, setDlg] = useState<{ open: boolean; p: Proposal | null }>({ open: false, p: null });
  const openOpps = opportunities.filter((o) => o.status === "open");
  const choices = openOpps.length ? openOpps : opportunities;
  return (
    <div className="space-y-3">
      {canWrite && (
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted">{choices.length ? "As propostas ficam associadas a uma oportunidade deste contacto." : "Crie primeiro uma oportunidade para este contacto."}</p>
          <Button size="sm" disabled={!choices.length} onClick={() => setDlg({ open: true, p: null })}><Plus className="h-4 w-4" /> Nova proposta</Button>
        </div>
      )}
      {isLoading ? <Spinner /> : !data?.items.length ? (
        <Empty title="Sem propostas" icon={<FileText className="h-8 w-8" />}>As propostas comerciais deste contacto aparecem aqui.</Empty>
      ) : (
        <ProposalTable items={data.items} showContact={false} onOpen={(p) => setDlg({ open: true, p })} />
      )}
      <ProposalDialog open={dlg.open} proposal={dlg.p} opportunities={dlg.p ? undefined : choices.map((o) => ({ id: o.id, title: o.title }))}
        onOpenChange={(o) => setDlg({ open: o, p: o ? dlg.p : null })} />
    </div>
  );
}
