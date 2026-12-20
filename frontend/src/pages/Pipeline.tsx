import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { Archive, CalendarDays, Columns3, Copy, LayoutList, ListOrdered, MoreHorizontal, Pencil, Plus, Shield, SlidersHorizontal, Star, Table2 } from "lucide-react";
import { toast } from "sonner";
import { Button, Dialog, Field, Input, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, PageHeader, Select, Spinner } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { KanbanBoard, type MoveRequest } from "@/components/kanban/Board";
import { ArchiveStageDialog, CardFieldsDialog, ReorderStagesDialog, StageDialog, type StageForm } from "@/components/kanban/dialogs";
import { ContactDrawer } from "@/components/leads/ContactDrawer";
import { NewLeadDialog } from "@/components/leads/NewLeadDialog";
import { OpportunityTable } from "@/components/kanban/OpportunityTable";
import { OpportunityGrid } from "@/components/kanban/OpportunityGrid";
import { OpportunityCalendar } from "@/components/kanban/OpportunityCalendar";
import { PipelinePermissionsDialog } from "@/components/kanban/PipelinePermissionsDialog";
import { ExportMenu } from "@/components/io/ExportMenu";
import { StageAutomationsDialog } from "@/components/automations/StageAutomationsDialog";
import { api, ApiError } from "@/lib/api";
import { SOURCE_LABELS, fmtEUR, label } from "@/lib/format";
import { useFacets, useLeadFacets, usePipelines } from "@/lib/hooks";
import type { Board, Opportunity, Stage } from "@/lib/types";
import { useSession } from "@/state/session";

function PipelineInner() {
  const { canWrite, isAdmin, tenantId, hasModule } = useSession();
  const [automations, setAutomations] = useState<Stage | null>(null);
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const { data: pipelines, isLoading } = usePipelines();
  const { data: facets } = useFacets();
  const { data: leadFacets } = useLeadFacets();
  const pipelineId = params.get("funil") ?? pipelines?.find((p) => p.is_default)?.id ?? pipelines?.[0]?.id;
  type View = "kanban" | "lista" | "tabela" | "calendario";
  const view = (params.get("vista") as View) ?? "kanban";
  const [filters, setFilters] = useState({ search: "", owner_id: "", priority: "", source: "", tag: "" });
  const [debounced, setDebounced] = useState(filters);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(filters), 250);
    return () => clearTimeout(t);
  }, [filters]);

  const boardKey = ["board", tenantId, pipelineId, debounced];
  const { data: board, isFetching } = useQuery({
    queryKey: boardKey,
    queryFn: () => api<Board>(`/opportunities/board/${pipelineId}`, { query: debounced }),
    enabled: !!pipelineId,
    placeholderData: (prev) => prev,
  });

  const [drawer, setDrawer] = useState<string | null>(null);
  const [stageDialog, setStageDialog] = useState<{ open: boolean; stage: Stage | null }>({ open: false, stage: null });
  const [archive, setArchive] = useState<{ stage: Stage; count: number } | null>(null);
  const [reorder, setReorder] = useState(false);
  const [cardFields, setCardFields] = useState(false);
  const [permissions, setPermissions] = useState(false);
  const [newLead, setNewLead] = useState<{ open: boolean; stageId?: string }>({ open: false });
  const [pipeDialog, setPipeDialog] = useState<{ mode: "create" | "rename"; name: string } | null>(null);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["board"] });
    qc.invalidateQueries({ queryKey: ["pipelines"] });
  };
  const err = (e: ApiError) => toast.error(e.message);

  const move = async (req: MoveRequest) => {
    try {
      const updated = await api<Opportunity>(`/opportunities/${req.opp.id}/move`, {
        method: "POST",
        body: { stage_id: req.stageId, index: req.index, version: req.opp.version, updates: req.updates ?? {} },
      });
      qc.invalidateQueries({ queryKey: ["board"] });
      return updated;
    } catch (e) {
      if ((e as ApiError).status === 409) qc.invalidateQueries({ queryKey: ["board"] });
      throw e;
    }
  };

  const stageBody = (f: StageForm) => ({
    name: f.name.trim(),
    color: f.color,
    kind: f.kind,
    probability: f.probability,
    required_fields: f.required_fields,
    loss_reasons: f.loss_reasons.split("\n").map((x) => x.trim()).filter(Boolean),
    ...(f.milestone ? { milestone: f.milestone } : { clear_milestone: true }),
    ...(f.max_days ? { max_days: Number(f.max_days) } : { clear_max_days: true }),
    ...(f.default_owner_id ? { default_owner_id: f.default_owner_id } : { clear_default_owner: true }),
  });

  const saveStage = useMutation({
    mutationFn: (f: StageForm) => {
      const body = stageBody(f);
      if (stageDialog.stage) return api(`/pipelines/${pipelineId}/stages/${stageDialog.stage.id}`, { method: "PATCH", body });
      const { clear_milestone: _a, clear_max_days: _b, clear_default_owner: _c, ...create } = body as Record<string, unknown>;
      return api(`/pipelines/${pipelineId}/stages`, { method: "POST", body: create });
    },
    onSuccess: () => {
      toast.success("Coluna guardada.");
      setStageDialog({ open: false, stage: null });
      refresh();
    },
    onError: err,
  });
  const duplicateStage = useMutation({
    mutationFn: (s: Stage) => api(`/pipelines/${pipelineId}/stages/${s.id}/duplicate`, { method: "POST" }),
    onSuccess: () => { toast.success("Coluna duplicada."); refresh(); },
    onError: err,
  });
  const archiveStage = useMutation({
    mutationFn: ({ stage, to }: { stage: Stage; to: string | null }) =>
      api<{ transferred: number }>(`/pipelines/${pipelineId}/stages/${stage.id}/archive`, { method: "POST", body: { transfer_to_stage_id: to } }),
    onSuccess: (r) => { toast.success(`Coluna arquivada${r.transferred ? ` · ${r.transferred} oportunidade(s) transferida(s)` : ""}.`); setArchive(null); refresh(); },
    onError: err,
  });
  const reorderStages = useMutation({
    mutationFn: (ids: string[]) => api(`/pipelines/${pipelineId}/stages/reorder`, { method: "POST", body: { stage_ids: ids } }),
    onSuccess: () => { toast.success("Ordem das colunas guardada."); setReorder(false); refresh(); },
    onError: err,
  });
  const pipelineAction = useMutation({
    mutationFn: async (a: { kind: "create" | "rename" | "duplicate" | "archive" | "default" | "fields" | "permissions"; name?: string; fields?: string[] }) => {
      if (a.kind === "permissions") return api(`/pipelines/${pipelineId}`, { method: "PATCH", body: { allowed_user_ids: a.fields } });
      if (a.kind === "create") return api<{ id: string }>("/pipelines", { method: "POST", body: { name: a.name } });
      if (a.kind === "rename") return api(`/pipelines/${pipelineId}`, { method: "PATCH", body: { name: a.name } });
      if (a.kind === "fields") return api(`/pipelines/${pipelineId}`, { method: "PATCH", body: { card_fields: a.fields } });
      if (a.kind === "duplicate") return api<{ id: string }>(`/pipelines/${pipelineId}/duplicate`, { method: "POST" });
      if (a.kind === "default") return api(`/pipelines/${pipelineId}/default`, { method: "POST" });
      return api(`/pipelines/${pipelineId}/archive`, { method: "POST" });
    },
    onSuccess: (r, a) => {
      const msg = { create: "Funil criado.", rename: "Funil renomeado.", duplicate: "Funil duplicado.", archive: "Funil arquivado.", default: "Funil definido como principal.", fields: "Campos dos cartões atualizados.", permissions: "Permissões do funil guardadas." }[a.kind];
      toast.success(msg);
      setPipeDialog(null);
      setCardFields(false);
      setPermissions(false);
      const newId = (r as { id?: string } | undefined)?.id;
      if ((a.kind === "create" || a.kind === "duplicate") && newId) setParams({ funil: newId });
      if (a.kind === "archive") setParams({});
      refresh();
    },
    onError: err,
  });

  const stages = board?.columns.map((c) => c.stage) ?? [];
  const shift = (s: Stage, dir: -1 | 1) => {
    const ids = stages.map((x) => x.id);
    const i = ids.indexOf(s.id);
    [ids[i], ids[i + dir]] = [ids[i + dir], ids[i]];
    reorderStages.mutate(ids);
  };
  const current = pipelines?.find((p) => p.id === pipelineId);
  const tags = useMemo(() => Array.from(new Set(board?.columns.flatMap((c) => c.cards.flatMap((o) => o.tags)) ?? [])).sort(), [board]);

  if (isLoading) return <Spinner />;
  if (!pipelines?.length)
    return (
      <div>
        <PageHeader title="Funil Comercial" />
        <p className="text-sm text-muted">Não existem funis ativos.</p>
        {isAdmin && <Button className="mt-3" onClick={() => setPipeDialog({ mode: "create", name: "" })}><Plus className="h-4 w-4" /> Criar funil</Button>}
      </div>
    );

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        title="Funil Comercial"
        subtitle={
          board && (
            <>
              {board.totals.count} oportunidades · Pipeline aberto {fmtEUR(board.totals.open_value)} · Previsão ponderada {fmtEUR(board.totals.forecast)}
              {isFetching && <Spinner className="ml-2 inline h-3 w-3" />}
            </>
          )
        }
        actions={
          <>
            <Select value={pipelineId} onChange={(e) => setParams({ funil: e.target.value, vista: view })} className="w-56" aria-label="Funil">
              {pipelines.map((p) => (
                <option key={p.id} value={p.id}>{p.name}{p.is_default ? " (principal)" : ""}</option>
              ))}
            </Select>
            <div className="flex rounded-lg border p-0.5" role="tablist" aria-label="Vista">
              {([
                ["kanban", "Kanban", Columns3],
                ["lista", "Lista", LayoutList],
                ["tabela", "Tabela", Table2],
                ["calendario", "Calendário", CalendarDays],
              ] as const).map(([v, lbl, Icon]) => (
                <button key={v} role="tab" aria-selected={view === v} onClick={() => setParams({ funil: pipelineId!, vista: v })}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1.5 text-sm ${view === v ? "bg-brand text-white" : "text-muted"}`}>
                  <Icon className="h-4 w-4" /> <span className="hidden xl:inline">{lbl}</span>
                </button>
              ))}
            </div>
            {canWrite && <ExportMenu path="/export/opportunities" query={{ pipeline_id: pipelineId }} />}
            {canWrite && <Button onClick={() => setNewLead({ open: true })}><Plus className="h-4 w-4" /> Nova lead</Button>}
            {isAdmin && (
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="outline" size="icon" aria-label="Gerir funil"><MoreHorizontal className="h-4 w-4" /></Button>
                </MenuTrigger>
                <MenuContent>
                  <MenuItem onSelect={() => setStageDialog({ open: true, stage: null })}><Plus className="h-4 w-4" /> Nova coluna</MenuItem>
                  <MenuItem onSelect={() => setReorder(true)}><ListOrdered className="h-4 w-4" /> Organizar colunas</MenuItem>
                  <MenuItem onSelect={() => setCardFields(true)}><SlidersHorizontal className="h-4 w-4" /> Campos dos cartões</MenuItem>
                  <MenuItem onSelect={() => setPermissions(true)}><Shield className="h-4 w-4" /> Permissões do funil</MenuItem>
                  <MenuSeparator />
                  <MenuItem onSelect={() => setPipeDialog({ mode: "create", name: "" })}><Plus className="h-4 w-4" /> Novo funil</MenuItem>
                  <MenuItem onSelect={() => setPipeDialog({ mode: "rename", name: current?.name ?? "" })}><Pencil className="h-4 w-4" /> Renomear funil</MenuItem>
                  <MenuItem onSelect={() => pipelineAction.mutate({ kind: "duplicate" })}><Copy className="h-4 w-4" /> Duplicar funil</MenuItem>
                  <MenuItem disabled={current?.is_default} onSelect={() => pipelineAction.mutate({ kind: "default" })}><Star className="h-4 w-4" /> Definir como principal</MenuItem>
                  <MenuSeparator />
                  <MenuItem danger onSelect={() => { if (window.confirm(`Arquivar o funil "${current?.name}"? As oportunidades mantêm-se e o funil pode ser restaurado.`)) pipelineAction.mutate({ kind: "archive" }); }}>
                    <Archive className="h-4 w-4" /> Arquivar funil
                  </MenuItem>
                </MenuContent>
              </Menu>
            )}
          </>
        }
      />

      <div className="mb-3 flex flex-wrap gap-2">
        <Input placeholder="Pesquisar no funil…" value={filters.search} onChange={(e) => setFilters({ ...filters, search: e.target.value })} className="h-9 w-56" />
        <Select value={filters.owner_id} onChange={(e) => setFilters({ ...filters, owner_id: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Responsável">
          <option value="">Todos os responsáveis</option>
          <option value="none">Sem responsável</option>
          {facets?.owners.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </Select>
        <Select value={filters.priority} onChange={(e) => setFilters({ ...filters, priority: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Prioridade">
          <option value="">Prioridade</option>
          <option value="alta">Alta</option>
          <option value="media">Média</option>
          <option value="baixa">Baixa</option>
        </Select>
        <Select value={filters.source} onChange={(e) => setFilters({ ...filters, source: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Origem">
          <option value="">Todas as origens</option>
          {leadFacets?.sources.map((s) => <option key={s} value={s}>{label(SOURCE_LABELS, s)}</option>)}
        </Select>
        {tags.length > 0 && (
          <Select value={filters.tag} onChange={(e) => setFilters({ ...filters, tag: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Tag">
            <option value="">Todas as tags</option>
            {tags.map((t) => <option key={t} value={t}>#{t}</option>)}
          </Select>
        )}
        {Object.values(filters).some(Boolean) && <Button variant="ghost" size="sm" className="h-9" onClick={() => setFilters({ search: "", owner_id: "", priority: "", source: "", tag: "" })}>Limpar filtros</Button>}
      </div>

      <div className="min-h-0 flex-1">
        {!board ? (
          <Spinner />
        ) : view === "kanban" ? (
          <KanbanBoard
            board={board}
            canWrite={canWrite}
            isAdmin={isAdmin}
            onOpen={(o) => setDrawer(o.contact_id)}
            move={move}
            onEditStage={(s) => setStageDialog({ open: true, stage: s })}
            onDuplicateStage={(s) => duplicateStage.mutate(s)}
            onArchiveStage={(stage, count) => setArchive({ stage, count })}
            onShiftStage={shift}
            onAddLead={(s) => setNewLead({ open: true, stageId: s.id })}
            onStageAutomations={hasModule("automacoes") ? setAutomations : undefined}
          />
        ) : view === "tabela" ? (
          <OpportunityGrid board={board} onOpen={(o) => setDrawer(o.contact_id)} />
        ) : view === "calendario" ? (
          <OpportunityCalendar board={board} onOpen={(o) => setDrawer(o.contact_id)} />
        ) : (
          <OpportunityTable board={board} onOpen={(o) => setDrawer(o.contact_id)} canWrite={canWrite} />
        )}
      </div>

      <StageAutomationsDialog stage={automations} onClose={() => setAutomations(null)} />
      <ContactDrawer contactId={drawer} onClose={() => { setDrawer(null); qc.invalidateQueries({ queryKey: ["board"] }); }} />
      <StageDialog open={stageDialog.open} stage={stageDialog.stage} onOpenChange={(o) => setStageDialog({ open: o, stage: o ? stageDialog.stage : null })} onSubmit={(f) => saveStage.mutate(f)} busy={saveStage.isPending} />
      <ArchiveStageDialog open={!!archive} onOpenChange={(o) => !o && setArchive(null)} stage={archive?.stage ?? null} stages={stages} count={archive?.count ?? 0} busy={archiveStage.isPending} onConfirm={(to) => archive && archiveStage.mutate({ stage: archive.stage, to })} />
      <ReorderStagesDialog open={reorder} onOpenChange={setReorder} stages={stages} busy={reorderStages.isPending} onSave={(ids) => reorderStages.mutate(ids)} />
      <CardFieldsDialog open={cardFields} onOpenChange={setCardFields} pipelineId={pipelineId} value={board?.pipeline.card_fields ?? []} busy={pipelineAction.isPending} onSave={(fields) => pipelineAction.mutate({ kind: "fields", fields })} />
      <PipelinePermissionsDialog open={permissions} onOpenChange={setPermissions} pipeline={current} busy={pipelineAction.isPending} onSave={(ids) => pipelineAction.mutate({ kind: "permissions", fields: ids })} />
      <NewLeadDialog open={newLead.open} onOpenChange={(o) => setNewLead({ open: o })} pipelineId={pipelineId} stageId={newLead.stageId} />
      <Dialog
        open={!!pipeDialog}
        onOpenChange={(o) => !o && setPipeDialog(null)}
        title={pipeDialog?.mode === "create" ? "Novo funil" : "Renomear funil"}
        description={pipeDialog?.mode === "create" ? "O funil é criado com as 10 fases padrão, todas editáveis." : undefined}
        footer={
          <>
            <Button variant="ghost" onClick={() => setPipeDialog(null)}>Cancelar</Button>
            <Button loading={pipelineAction.isPending} disabled={!pipeDialog?.name.trim()} onClick={() => pipeDialog && pipelineAction.mutate({ kind: pipeDialog.mode, name: pipeDialog.name.trim() })}>Guardar</Button>
          </>
        }
      >
        <Field label="Nome do funil">
          <Input autoFocus value={pipeDialog?.name ?? ""} maxLength={120} onChange={(e) => pipeDialog && setPipeDialog({ ...pipeDialog, name: e.target.value })} placeholder="Ex.: Recrutamento, Franchising, Pós-venda…" />
        </Field>
      </Dialog>
    </div>
  );
}

export default function PipelinePage() {
  return (
    <RequireTenant>
      <PipelineInner />
    </RequireTenant>
  );
}
