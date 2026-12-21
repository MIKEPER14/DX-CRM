import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, Card, Dialog, Input, PageHeader, Spinner } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";
import { useSession } from "@/state/session";

interface Settings {
  retention: Record<string, number>;
  labels: Record<string, string>;
  min_days: number;
  last_run_at: string | null;
  last_result: Record<string, number>;
  preview: Record<string, number>;
}
interface Erasure {
  id: string;
  contact_id: string | null;
  reason: string;
  source: string;
  counts: Record<string, number>;
  requested_by: string | null;
  created_at: string;
}

const UNIT: Record<string, string> = { inactive_contacts_months: "meses" };

function PrivacyInner() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["privacy", tenantId], queryFn: () => api<Settings>("/privacy/settings") });
  const erasures = useQuery({ queryKey: ["erasures", tenantId], queryFn: () => api<Erasure[]>("/privacy/erasures") });
  const [form, setForm] = useState<Record<string, number>>({});
  const [preview, setPreview] = useState<Record<string, number> | null>(null);
  const [confirmRun, setConfirmRun] = useState(false);
  useEffect(() => {
    if (data) { setForm(data.retention); setPreview(data.preview); }
  }, [data]);
  const doPreview = useMutation({
    mutationFn: () => api<Record<string, number>>("/privacy/settings/preview", { method: "POST", body: { retention: form } }),
    onSuccess: setPreview,
    onError: (e: ApiError) => toast.error(e.message),
  });
  const save = useMutation({
    mutationFn: () => api<Settings>("/privacy/settings", { method: "PUT", body: { retention: form } }),
    onSuccess: () => { toast.success("Políticas de retenção guardadas. O worker aplica-as diariamente."); qc.invalidateQueries({ queryKey: ["privacy"] }); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const run = useMutation({
    mutationFn: () => api<Record<string, number>>("/privacy/settings/run", { method: "POST", body: { confirm: true } }),
    onSuccess: (r) => {
      toast.success(`Retenção aplicada: ${Object.values(r).reduce((a, b) => a + b, 0)} registos tratados.`);
      setConfirmRun(false);
      qc.invalidateQueries({ queryKey: ["privacy"] });
      qc.invalidateQueries({ queryKey: ["erasures"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (isLoading || !data) return <Spinner />;
  const dirty = JSON.stringify(form) !== JSON.stringify(data.retention);
  const anyOn = Object.values(data.retention).some(Boolean);

  return (
    <div className="max-w-4xl space-y-4">
      <PageHeader title="Privacidade e RGPD" subtitle="Políticas de retenção, pedidos dos titulares e registo de eliminações desta empresa." />
      <Card className="p-5 text-sm">
        <h2 className="font-semibold">Pedidos dos titulares dos dados</h2>
        <p className="mt-1 text-muted">
          A exportação (direito de acesso e portabilidade) e a eliminação (direito ao apagamento) fazem-se na ficha do contacto,
          separador <strong>Consentimento</strong>. A eliminação anonimiza o contacto: os valores comerciais mantêm-se nos relatórios, mas
          nome, email, telefone, mensagens, notas e ficheiros são apagados. As listas de exclusão de newsletters mantêm-se, para garantir que a
          pessoa não volta a ser contactada.
        </p>
      </Card>
      <Card className="p-5">
        <h2 className="font-semibold">Políticas de retenção</h2>
        <p className="mt-1 text-sm text-muted">
          Tudo desligado por omissão (0). Quando definidas, o worker apaga diariamente os registos mais antigos do que o prazo. Mínimo de {data.min_days} dias;
          contactos só após 6 meses sem atividade e sem oportunidades abertas (contactos de demonstração nunca são tratados).
        </p>
        <table className="mt-4 w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr><th className="py-2">Dados</th><th className="w-40 py-2">Prazo</th><th className="w-40 py-2 text-right">Seriam tratados agora</th></tr></thead>
          <tbody>
            {Object.entries(data.labels).map(([k, label]) => (
              <tr key={k} className="border-t">
                <td className="py-2 pr-3">{label}</td>
                <td className="py-2">
                  <div className="flex items-center gap-2">
                    <Input type="number" min={0} className="h-9 w-24" value={form[k] ?? 0} aria-label={label}
                      onChange={(e) => setForm({ ...form, [k]: Math.max(0, Number(e.target.value) || 0) })} />
                    <span className="text-xs text-muted">{UNIT[k] ?? "dias"}</span>
                  </div>
                </td>
                <td className="py-2 text-right tabular-nums">{form[k] ? fmtNum(preview?.[k] ?? 0) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="outline" loading={doPreview.isPending} onClick={() => doPreview.mutate()}>Simular</Button>
          <Button disabled={!dirty} loading={save.isPending} onClick={() => save.mutate()}>Guardar políticas</Button>
          <Button variant="danger" disabled={!anyOn || dirty} onClick={() => setConfirmRun(true)}>Aplicar agora</Button>
        </div>
        <p className="mt-3 text-xs text-muted">
          Última aplicação: {data.last_run_at ? `${fmtDateTime(data.last_run_at)} (${Object.entries(data.last_result).filter(([, v]) => v).map(([k, v]) => `${data.labels[k] ?? k}: ${v}`).join("; ") || "nada a tratar"})` : "nunca"}.
        </p>
      </Card>
      <Card className="overflow-x-auto">
        <div className="p-5 pb-2"><h2 className="font-semibold">Registo de eliminações</h2><p className="mt-1 text-sm text-muted">Não guarda os dados apagados: só quando, porquê, por quem e quantos registos.</p></div>
        <table className="w-full text-sm">
          <thead className="surface-2 text-left text-xs text-muted"><tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Origem</th><th className="px-3 py-2">Motivo</th><th className="px-3 py-2">Por</th><th className="px-3 py-2">Registos</th></tr></thead>
          <tbody>
            {erasures.data?.length === 0 && <tr><td colSpan={5} className="px-3 py-6 text-center text-muted">Ainda não foram eliminados dados pessoais.</td></tr>}
            {erasures.data?.map((e) => (
              <tr key={e.id} className="border-t">
                <td className="whitespace-nowrap px-3 py-2 text-xs">{fmtDateTime(e.created_at)}</td>
                <td className="px-3 py-2 text-xs">{e.source === "retencao" ? "Política de retenção" : "Pedido do titular"}</td>
                <td className="px-3 py-2">{e.reason}</td>
                <td className="px-3 py-2 text-xs">{e.requested_by ?? "Sistema"}</td>
                <td className="px-3 py-2 text-xs">{Object.values(e.counts).reduce((a, b) => a + b, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <Dialog open={confirmRun} onOpenChange={setConfirmRun} title="Aplicar as políticas de retenção agora?"
        description="Os registos mais antigos do que os prazos definidos são apagados e os contactos inativos anonimizados. Não é possível desfazer."
        footer={<><Button variant="ghost" onClick={() => setConfirmRun(false)}>Cancelar</Button><Button variant="danger" loading={run.isPending} onClick={() => run.mutate()}>Aplicar</Button></>}>
        <span />
      </Dialog>
    </div>
  );
}

export default function PrivacyPage() {
  return <RequireTenant><PrivacyInner /></RequireTenant>;
}
