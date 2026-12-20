import { useEffect, useMemo, useRef, useState } from "react";
import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  closestCorners,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragOverEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { ArrowLeft, ArrowRight, Copy, MoreVertical, Pencil, Archive, Plus, Zap } from "lucide-react";
import { toast } from "sonner";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { fmtEUR } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Board, ColumnStats, Opportunity, Stage } from "@/lib/types";
import { CardBody, SortableCard } from "./OpportunityCard";
import { RequiredFieldsDialog } from "./dialogs";

type Items = Record<string, string[]>;

export interface MoveRequest {
  opp: Opportunity;
  stageId: string;
  index: number | null;
  updates?: Record<string, string>;
}

function Column({
  stage,
  stats,
  ids,
  cards,
  fields,
  stages,
  canWrite,
  isAdmin,
  onOpen,
  onMenuMove,
  onEdit,
  onDuplicate,
  onArchive,
  onShift,
  onAddLead,
  onAutomations,
  first,
  last,
}: {
  stage: Stage;
  stats: ColumnStats;
  ids: string[];
  cards: Record<string, Opportunity>;
  fields: string[];
  stages: Stage[];
  canWrite: boolean;
  isAdmin: boolean;
  onOpen: (o: Opportunity) => void;
  onMenuMove: (o: Opportunity, stageId: string) => void;
  onEdit: (s: Stage) => void;
  onDuplicate: (s: Stage) => void;
  onArchive: (s: Stage) => void;
  onShift: (s: Stage, dir: -1 | 1) => void;
  onAddLead: (s: Stage) => void;
  onAutomations?: (s: Stage) => void;
  first: boolean;
  last: boolean;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: stage.id });
  return (
    <div className="flex w-[290px] shrink-0 flex-col rounded-2xl surface-2 border">
      <div className="rounded-t-2xl border-b px-3 pb-2 pt-3" style={{ boxShadow: `inset 0 3px 0 ${stage.color}` }}>
        <div className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: stage.color }} />
          <h3 className="truncate text-sm font-semibold" title={stage.name}>{stage.name}</h3>
          <span className="rounded-full bg-black/5 px-1.5 text-xs dark:bg-white/10">{stats.count}</span>
          {stage.kind !== "open" && (
            <span className={cn("rounded px-1 text-[10px] font-semibold uppercase", stage.kind === "won" ? "text-green-600" : "text-red-600")}>
              {stage.kind === "won" ? "Ganho" : "Perdido"}
            </span>
          )}
          {isAdmin && (
            <Menu>
              <MenuTrigger className="ml-auto rounded-md p-1 text-muted hover:bg-black/5 dark:hover:bg-white/10" aria-label={`Opções da coluna ${stage.name}`}>
                <MoreVertical className="h-4 w-4" />
              </MenuTrigger>
              <MenuContent>
                <MenuItem onSelect={() => onEdit(stage)}><Pencil className="h-4 w-4" /> Editar coluna</MenuItem>
                <MenuItem onSelect={() => onDuplicate(stage)}><Copy className="h-4 w-4" /> Duplicar</MenuItem>
                {onAutomations && (
                  <MenuItem onSelect={() => onAutomations(stage)}><Zap className="h-4 w-4" /> Automações e alertas</MenuItem>
                )}
                <MenuItem disabled={first} onSelect={() => onShift(stage, -1)}><ArrowLeft className="h-4 w-4" /> Mover para a esquerda</MenuItem>
                <MenuItem disabled={last} onSelect={() => onShift(stage, 1)}><ArrowRight className="h-4 w-4" /> Mover para a direita</MenuItem>
                <MenuSeparator />
                <MenuItem danger onSelect={() => onArchive(stage)}><Archive className="h-4 w-4" /> Arquivar coluna</MenuItem>
              </MenuContent>
            </Menu>
          )}
        </div>
        <div className="mt-2 grid grid-cols-2 gap-x-2 gap-y-0.5 text-[11px] text-muted">
          <span title="Valor total">Total <b className="text-[var(--text)]">{fmtEUR(stats.total_value)}</b></span>
          <span title={`Valor ponderado (${stage.probability}%)`}>Ponderado <b className="text-[var(--text)]">{fmtEUR(stats.weighted_value)}</b></span>
          <span title="Tempo médio de permanência">Média {stats.avg_days} d</span>
          <span className={cn(stats.overdue > 0 && "font-semibold text-red-600")} title="Oportunidades em atraso">{stats.overdue} em atraso</span>
        </div>
      </div>
      <div ref={setNodeRef} className={cn("flex min-h-24 flex-1 flex-col gap-2 overflow-y-auto p-2 scroll-thin transition-colors", isOver && "bg-brand/5")}>
        <SortableContext items={ids} strategy={verticalListSortingStrategy}>
          {ids.map((id) =>
            cards[id] ? (
              <SortableCard key={id} o={cards[id]} fields={fields} stages={stages} onOpen={onOpen} onMove={onMenuMove} canWrite={canWrite} disabled={!canWrite} />
            ) : null,
          )}
        </SortableContext>
        {ids.length === 0 && <div className="rounded-xl border border-dashed py-6 text-center text-xs text-muted">Arraste oportunidades para aqui</div>}
      </div>
      {canWrite && stage.kind === "open" && (
        <button onClick={() => onAddLead(stage)} className="m-2 mt-0 flex items-center justify-center gap-1 rounded-lg py-1.5 text-xs text-muted hover:bg-black/5 dark:hover:bg-white/10">
          <Plus className="h-3.5 w-3.5" /> Nova lead nesta fase
        </button>
      )}
    </div>
  );
}

export function KanbanBoard({
  board,
  canWrite,
  isAdmin,
  onOpen,
  move,
  onEditStage,
  onDuplicateStage,
  onArchiveStage,
  onShiftStage,
  onAddLead,
  onStageAutomations,
}: {
  board: Board;
  canWrite: boolean;
  isAdmin: boolean;
  onOpen: (o: Opportunity) => void;
  move: (req: MoveRequest) => Promise<Opportunity>;
  onEditStage: (s: Stage) => void;
  onDuplicateStage: (s: Stage) => void;
  onArchiveStage: (s: Stage, count: number) => void;
  onShiftStage: (s: Stage, dir: -1 | 1) => void;
  onAddLead: (s: Stage) => void;
  onStageAutomations?: (s: Stage) => void;
}) {
  const stages = board.columns.map((c) => c.stage);
  const serverItems = useMemo<Items>(() => Object.fromEntries(board.columns.map((c) => [c.stage.id, c.cards.map((o) => o.id)])), [board]);
  const serverCards = useMemo(() => Object.fromEntries(board.columns.flatMap((c) => c.cards.map((o) => [o.id, o]))), [board]);
  const [items, setItems] = useState<Items>(serverItems);
  const [cards, setCards] = useState<Record<string, Opportunity>>(serverCards);
  const [activeId, setActiveId] = useState<string | null>(null);
  const snapshot = useRef<Items | null>(null);
  const startContainer = useRef<string | null>(null);
  const [pending, setPending] = useState<{ req: MoveRequest; missing: string[]; stage: Stage; prev: Items } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!activeId && !pending) {
      setItems(serverItems);
      setCards(serverCards);
    }
  }, [serverItems, serverCards]); // eslint-disable-line react-hooks/exhaustive-deps

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const findContainer = (id: string, src: Items = items) => (id in src ? id : Object.keys(src).find((k) => src[k].includes(id)) ?? null);

  const execute = async (req: MoveRequest, prev: Items) => {
    try {
      const updated = await move(req);
      setCards((c) => ({ ...c, [updated.id]: updated }));
    } catch (e) {
      const err = e as ApiError;
      const detail = err.detail as { missing_fields?: string[] } | undefined;
      if (err.status === 422 && detail?.missing_fields) {
        const stage = stages.find((s) => s.id === req.stageId)!;
        setPending({ req, missing: detail.missing_fields, stage, prev });
        return;
      }
      setItems(prev);
      toast.error(err.message || "Não foi possível mover a oportunidade.");
    }
  };

  const onStart = (e: DragStartEvent) => {
    setActiveId(String(e.active.id));
    snapshot.current = items;
    startContainer.current = findContainer(String(e.active.id));
  };

  const onOver = (e: DragOverEvent) => {
    const { active, over } = e;
    if (!over) return;
    const a = String(active.id);
    const o = String(over.id);
    const from = findContainer(a);
    const to = findContainer(o);
    if (!from || !to || from === to) return;
    setItems((prev) => {
      const fromItems = prev[from].filter((x) => x !== a);
      const toItems = [...prev[to]];
      const overIndex = toItems.indexOf(o);
      const idx = overIndex >= 0 ? overIndex : toItems.length;
      toItems.splice(idx, 0, a);
      return { ...prev, [from]: fromItems, [to]: toItems };
    });
  };

  const onEnd = (e: DragEndEvent) => {
    const a = String(e.active.id);
    setActiveId(null);
    const prev = snapshot.current ?? items;
    if (!e.over) {
      setItems(prev);
      return;
    }
    const container = findContainer(a);
    if (!container) return;
    let next = items;
    const overId = String(e.over.id);
    const oldIndex = items[container].indexOf(a);
    const overIndex = items[container].indexOf(overId);
    if (overIndex >= 0 && overIndex !== oldIndex) {
      next = { ...items, [container]: arrayMove(items[container], oldIndex, overIndex) };
      setItems(next);
    }
    const index = next[container].indexOf(a);
    const unchanged = container === startContainer.current && prev[container].indexOf(a) === index;
    if (unchanged) return;
    execute({ opp: cards[a], stageId: container, index }, prev);
  };

  const menuMove = (o: Opportunity, stageId: string) => {
    const prev = items;
    const from = findContainer(o.id)!;
    const next = { ...items, [from]: items[from].filter((x) => x !== o.id), [stageId]: [...items[stageId], o.id] };
    setItems(next);
    execute({ opp: o, stageId, index: null }, prev);
  };

  const statsFor = (s: Stage): ColumnStats => board.columns.find((c) => c.stage.id === s.id)!.stats;
  const fields = board.pipeline.card_fields;
  const active = activeId ? cards[activeId] : null;

  return (
    <>
      <DndContext sensors={sensors} collisionDetection={closestCorners} onDragStart={onStart} onDragOver={onOver} onDragEnd={onEnd} onDragCancel={() => { setActiveId(null); if (snapshot.current) setItems(snapshot.current); }}>
        <div className="flex h-full gap-3 overflow-x-auto pb-3 scroll-thin">
          {stages.map((s, i) => (
            <Column
              key={s.id}
              stage={s}
              stats={statsFor(s)}
              ids={items[s.id] ?? []}
              cards={cards}
              fields={fields}
              stages={stages}
              canWrite={canWrite}
              isAdmin={isAdmin}
              onOpen={onOpen}
              onMenuMove={menuMove}
              onEdit={onEditStage}
              onDuplicate={onDuplicateStage}
              onArchive={(st) => onArchiveStage(st, (items[st.id] ?? []).length)}
              onShift={onShiftStage}
              onAddLead={onAddLead}
              onAutomations={onStageAutomations}
              first={i === 0}
              last={i === stages.length - 1}
            />
          ))}
        </div>
        <DragOverlay>{active ? <CardBody o={active} fields={fields} stages={stages} onOpen={() => {}} canWrite={false} dragging /> : null}</DragOverlay>
      </DndContext>
      <RequiredFieldsDialog
        open={!!pending}
        stage={pending?.stage ?? null}
        missing={pending?.missing ?? []}
        busy={busy}
        onCancel={() => {
          if (pending) setItems(pending.prev);
          setPending(null);
        }}
        onSubmit={async (updates) => {
          if (!pending) return;
          setBusy(true);
          const p = pending;
          setPending(null);
          await execute({ ...p.req, updates }, p.prev);
          setBusy(false);
        }}
      />
    </>
  );
}
