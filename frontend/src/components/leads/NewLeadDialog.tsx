import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, Dialog, Field, Input, Select, Textarea } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useFacets, usePipelines } from "@/lib/hooks";

export function NewLeadDialog({
  open,
  onOpenChange,
  pipelineId,
  stageId,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  pipelineId?: string;
  stageId?: string;
}) {
  const qc = useQueryClient();
  const { data: pipelines } = usePipelines();
  const { data: facets } = useFacets();
  const empty = { first_name: "", last_name: "", email: "", phone: "", company_name: "", service: "", budget: "", message: "", owner_id: "", pipeline_id: "", stage_id: "", consent: "" };
  const [f, setF] = useState(empty);
  useEffect(() => {
    if (open) setF({ ...empty, pipeline_id: pipelineId ?? "", stage_id: stageId ?? "" });
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const pipeline = pipelines?.find((p) => p.id === (f.pipeline_id || pipelines?.find((x) => x.is_default)?.id));
  const m = useMutation({
    mutationFn: () =>
      api("/leads", {
        method: "POST",
        body: {
          first_name: f.first_name,
          last_name: f.last_name,
          email: f.email || null,
          phone: f.phone || null,
          company_name: f.company_name || null,
          service: f.service || null,
          budget: f.budget ? Number(f.budget) : null,
          message: f.message || null,
          owner_id: f.owner_id || null,
          pipeline_id: pipeline?.id ?? null,
          stage_id: f.stage_id || null,
          consent: f.consent === "" ? null : f.consent === "sim",
        },
      }),
    onSuccess: () => {
      toast.success("Lead criada.");
      qc.invalidateQueries();
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title="Nova lead"
      description="Se o email ou telefone já existir, a entrada é associada ao contacto e à oportunidade em aberto."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={m.isPending} disabled={!f.email && !f.phone} onClick={() => m.mutate()}>Criar lead</Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nome"><Input value={f.first_name} onChange={set("first_name")} autoFocus /></Field>
        <Field label="Apelido"><Input value={f.last_name} onChange={set("last_name")} /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Telefone"><Input value={f.phone} onChange={set("phone")} placeholder="+351 9xx xxx xxx" /></Field>
        <Field label="Empresa"><Input value={f.company_name} onChange={set("company_name")} /></Field>
        <Field label="Serviço pretendido"><Input value={f.service} onChange={set("service")} /></Field>
        <Field label="Orçamento / valor (€)"><Input type="number" min={0} value={f.budget} onChange={set("budget")} /></Field>
        <Field label="Responsável">
          <Select value={f.owner_id} onChange={set("owner_id")}>
            <option value="">Sem responsável</option>
            {facets?.owners.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </Select>
        </Field>
        <Field label="Funil">
          <Select value={pipeline?.id ?? ""} onChange={(e) => setF({ ...f, pipeline_id: e.target.value, stage_id: "" })}>
            {pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Fase">
          <Select value={f.stage_id} onChange={set("stage_id")}>
            <option value="">Primeira fase</option>
            {pipeline?.stages.filter((s) => s.kind === "open").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <Field label="Consentimento de marketing">
          <Select value={f.consent} onChange={set("consent")}>
            <option value="">Não registado</option>
            <option value="sim">Concedido</option>
            <option value="nao">Recusado</option>
          </Select>
        </Field>
        <Field label="Mensagem / notas" className="sm:col-span-2"><Textarea value={f.message} onChange={set("message")} /></Field>
      </div>
    </Dialog>
  );
}
