"""Automações comerciais: workflows (construtor visual), execuções, testes e modelos prontos."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import Channel, Pipeline, Stage, Workflow, WorkflowRun
from ..serializers import _iso
from ..services import notifications as notif
from ..services import workflow_templates as tpl
from ..services import workflows as wfs

router = APIRouter(prefix="/workflows", tags=["Automações"])

CATEGORIES = {"workflow": "Workflow", "follow_up": "Follow-up", "coluna": "Automação de coluna", "alerta": "Alerta"}


class WorkflowIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    category: str = Field(default="workflow", pattern="^(workflow|follow_up|coluna|alerta)$")
    trigger_type: str
    trigger_config: dict = Field(default_factory=dict)
    graph: dict


class StateIn(BaseModel):
    enabled: bool | None = None
    mode: str | None = Field(default=None, pattern="^(test|live)$")


class TestIn(BaseModel):
    opportunity_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    event: dict = Field(default_factory=dict)


class FromTemplateIn(BaseModel):
    template: str
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=160)


def wf_out(w: Workflow, extra: dict | None = None) -> dict:
    return {"id": str(w.id), "tenant_id": str(w.tenant_id), "name": w.name, "description": w.description,
            "category": w.category, "trigger_type": w.trigger_type,
            "trigger_label": wfs.TRIGGERS.get(w.trigger_type, {}).get("label"), "trigger_config": w.trigger_config or {},
            "graph": w.graph or {"nodes": [], "edges": []}, "summary": wfs.graph_summary(w.graph or {}),
            "enabled": w.enabled, "mode": w.mode, "run_count": w.run_count, "error_count": w.error_count,
            "last_run_at": _iso(w.last_run_at), "last_error": w.last_error, "activated_at": _iso(w.activated_at),
            "is_demo": w.is_demo, "created_at": _iso(w.created_at), "updated_at": _iso(w.updated_at), **(extra or {})}


def _get(ctx: Ctx, wid: uuid.UUID) -> Workflow:
    w = ctx.db.get(Workflow, wid)
    if not w:
        raise HTTPException(404, "Workflow não encontrado.")
    return w


@router.get("/catalog")
def catalog(ctx: Ctx = Depends(get_ctx)):
    tid = ctx.active_tenant_id
    pipelines, channels, users = [], [], []
    if tid:
        for p in ctx.db.scalars(select(Pipeline).where(Pipeline.tenant_id == tid, Pipeline.archived.is_(False))
                                .order_by(Pipeline.position, Pipeline.name)):
            pipelines.append({"id": str(p.id), "name": p.name, "stages": [
                {"id": str(s.id), "name": s.name, "kind": s.kind.value, "max_days": s.max_days}
                for s in p.stages if not s.archived]})
        channels = [{"id": str(c.id), "name": c.name, "kind": c.kind, "mode": c.mode, "is_demo": c.is_demo}
                    for c in ctx.db.scalars(select(Channel).where(Channel.tenant_id == tid, Channel.enabled.is_(True),
                                                                  Channel.kind.in_(["email", "whatsapp"])))]
        users = [{"id": str(u.id), "name": u.name, "role": u.role.value} for u in notif.tenant_users(ctx.db, tid)]
    return {
        "triggers": [{"key": k, **v} for k, v in wfs.TRIGGERS.items()],
        "actions": [{"key": k, **v} for k, v in wfs.ACTIONS.items()],
        "condition_fields": [{"key": k, "label": v[0], "type": v[1]} for k, v in wfs.CONDITION_FIELDS.items()],
        "operators": [{"key": k, "label": v} for k, v in wfs.OPERATORS.items()],
        "updatable_fields": [{"key": k, "label": v} for k, v in wfs.UPDATABLE_FIELDS.items()],
        "marketing_alerts": [{"key": k, "label": v} for k, v in wfs.MARKETING_ALERTS.items()],
        "recipients": [{"key": k, "label": v} for k, v in notif.RECIPIENTS.items()],
        "variables": wfs.TEMPLATE_VARIABLES,
        "templates": tpl.catalog(),
        "categories": [{"key": k, "label": v} for k, v in CATEGORIES.items()],
        "limits": {"max_nodes": wfs.MAX_NODES, "max_depth": wfs.MAX_DEPTH, "max_runs_per_hour": wfs.MAX_RUNS_PER_HOUR,
                   "max_wait_days": wfs.MAX_WAIT_DAYS},
        "pipelines": pipelines, "channels": channels, "users": users,
    }


@router.get("")
def list_workflows(category: str | None = None, stage_id: uuid.UUID | None = None, ctx: Ctx = Depends(get_ctx)):
    q = select(Workflow).order_by(Workflow.created_at.desc())
    if category:
        q = q.where(Workflow.category == category)
    if stage_id:
        q = q.where(Workflow.trigger_config["stage_id"].astext == str(stage_id))
    rows = ctx.db.scalars(q).all()
    waiting = dict(ctx.db.execute(select(WorkflowRun.workflow_id, func.count()).where(
        WorkflowRun.status == "waiting").group_by(WorkflowRun.workflow_id)).all())
    return [wf_out(w, {"waiting": waiting.get(w.id, 0)}) for w in rows]


@router.post("", status_code=201)
def create_workflow(body: WorkflowIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    cfg = wfs.validate_trigger(ctx.db, tid, body.trigger_type, body.trigger_config)
    graph = wfs.validate_graph(ctx.db, tid, body.graph)
    from ..models import Tenant

    t = ctx.db.get(Tenant, tid)
    w = Workflow(tenant_id=tid, name=body.name.strip(), description=body.description, category=body.category,
                 trigger_type=body.trigger_type, trigger_config=cfg, graph=graph, enabled=False, mode="test",
                 secret_encrypted=wfs.new_secret(), created_by=ctx.user.id, is_demo=bool(t and t.is_demo))
    ctx.db.add(w)
    ctx.db.flush()
    audit(ctx.db, "workflow_created", user_id=ctx.user.id, tenant_id=tid, entity="workflow", entity_id=w.id,
          data={"name": w.name, "trigger": w.trigger_type})
    return wf_out(w)


@router.post("/from-template", status_code=201)
def from_template(body: FromTemplateIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    spec = tpl.TEMPLATES.get(body.template)
    if not spec:
        raise HTTPException(404, "Modelo desconhecido.")
    cfg = dict(spec.get("trigger_config") or {})
    name = body.name or spec["name"]
    if spec.get("needs_stage"):
        st = ctx.db.get(Stage, body.stage_id) if body.stage_id else None
        if not st or st.tenant_id != tid:
            raise HTTPException(422, "Escolha a coluna do Kanban.")
        cfg |= {"pipeline_id": str(st.pipeline_id), "stage_id": str(st.id)}
        name = body.name or f"{spec['name'].split(':')[0]} «{st.name}»: {spec['name'].split(': ', 1)[-1]}"
    elif body.pipeline_id:
        cfg["pipeline_id"] = str(body.pipeline_id)
    return create_workflow(WorkflowIn(name=name[:160], description=spec["description"], category=spec["category"],
                                      trigger_type=spec["trigger_type"], trigger_config=cfg,
                                      graph=spec["graph"]({})), ctx)


@router.get("/runs")
def list_runs(status: str | None = None, workflow_id: uuid.UUID | None = None,
              opportunity_id: uuid.UUID | None = None, limit: int = Query(50, ge=1, le=200),
              ctx: Ctx = Depends(get_ctx)):
    q = select(WorkflowRun, Workflow.name).join(Workflow, Workflow.id == WorkflowRun.workflow_id)
    if status:
        q = q.where(WorkflowRun.status == status)
    if workflow_id:
        q = q.where(WorkflowRun.workflow_id == workflow_id)
    if opportunity_id:
        q = q.where(WorkflowRun.opportunity_id == opportunity_id)
    rows = ctx.db.execute(q.order_by(WorkflowRun.started_at.desc()).limit(limit)).all()
    return [wfs.run_out(r, name) for r, name in rows]


@router.get("/runs/{rid}")
def get_run(rid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    r = ctx.db.get(WorkflowRun, rid)
    if not r:
        raise HTTPException(404, "Execução não encontrada.")
    w = ctx.db.get(Workflow, r.workflow_id)
    return wfs.run_out(r, w.name if w else None)


@router.post("/runs/{rid}/cancel")
def cancel_run(rid: uuid.UUID, ctx: Ctx = Depends(admin)):
    r = ctx.db.get(WorkflowRun, rid)
    if not r:
        raise HTTPException(404, "Execução não encontrada.")
    if r.status != "waiting":
        raise HTTPException(409, "Só é possível cancelar execuções em espera.")
    r.status, r.finished_at, r.resume_at = "cancelled", wfs._now(), None
    r.steps = [*(r.steps or []), {"node_id": None, "type": None, "label": "Cancelada", "status": "cancelled",
                                  "detail": f"Cancelada por {ctx.user.name}.", "at": wfs._now().isoformat(timespec="seconds")}]
    audit(ctx.db, "workflow_run_cancelled", user_id=ctx.user.id, tenant_id=r.tenant_id, entity="workflow_run",
          entity_id=r.id)
    return wfs.run_out(r)


@router.get("/{wid}")
def get_workflow(wid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    return wf_out(_get(ctx, wid))


@router.put("/{wid}")
def update_workflow(wid: uuid.UUID, body: WorkflowIn, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    w.trigger_config = wfs.validate_trigger(ctx.db, w.tenant_id, body.trigger_type, body.trigger_config)
    w.graph = wfs.validate_graph(ctx.db, w.tenant_id, body.graph)
    w.name, w.description, w.category, w.trigger_type = body.name.strip(), body.description, body.category, \
        body.trigger_type
    if w.mode == "live" and wfs.graph_summary(w.graph)["has_external"] and w.activated_by != ctx.user.id:
        # Alterar um workflow com envios externos volta a exigir autorização explícita do modo de produção.
        w.mode = "test"
    audit(ctx.db, "workflow_updated", user_id=ctx.user.id, tenant_id=w.tenant_id, entity="workflow", entity_id=w.id,
          data={"name": w.name, "mode": w.mode})
    ctx.db.flush()
    return wf_out(w)


@router.post("/{wid}/state")
def set_state(wid: uuid.UUID, body: StateIn, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    if body.mode is not None and body.mode != w.mode:
        w.mode = body.mode
        if body.mode == "live":
            w.activated_by, w.activated_at = ctx.user.id, wfs._now()
        audit(ctx.db, "workflow_live_authorized" if body.mode == "live" else "workflow_test_mode",
              user_id=ctx.user.id, tenant_id=w.tenant_id, entity="workflow", entity_id=w.id,
              data={"name": w.name, "actions": wfs.graph_summary(w.graph or {})["actions"]})
    if body.enabled is not None and body.enabled != w.enabled:
        w.enabled = body.enabled
        if body.enabled and not w.activated_by:
            w.activated_by, w.activated_at = ctx.user.id, wfs._now()
        audit(ctx.db, "workflow_enabled" if body.enabled else "workflow_disabled", user_id=ctx.user.id,
              tenant_id=w.tenant_id, entity="workflow", entity_id=w.id, data={"name": w.name, "mode": w.mode})
    ctx.db.flush()
    return wf_out(w)


@router.post("/{wid}/duplicate", status_code=201)
def duplicate(wid: uuid.UUID, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    c = Workflow(tenant_id=w.tenant_id, name=f"{w.name} (cópia)"[:160], description=w.description,
                 category=w.category, trigger_type=w.trigger_type, trigger_config=dict(w.trigger_config or {}),
                 graph=w.graph, enabled=False, mode="test", secret_encrypted=wfs.new_secret(),
                 created_by=ctx.user.id, is_demo=w.is_demo)
    ctx.db.add(c)
    ctx.db.flush()
    return wf_out(c)


@router.delete("/{wid}")
def delete_workflow(wid: uuid.UUID, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    audit(ctx.db, "workflow_deleted", user_id=ctx.user.id, tenant_id=w.tenant_id, entity="workflow", entity_id=w.id,
          data={"name": w.name, "runs": w.run_count})
    ctx.db.delete(w)
    return {"ok": True}


@router.post("/{wid}/test")
def test_workflow(wid: uuid.UUID, body: TestIn, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    if not body.opportunity_id and not body.contact_id:
        raise HTTPException(422, "Escolha uma oportunidade ou um contacto para testar.")
    run = wfs.test_run(ctx.db, w, opportunity_id=body.opportunity_id, contact_id=body.contact_id,
                       event=body.event, user_id=ctx.user.id)
    if not run.contact_id and not run.opportunity_id:
        raise HTTPException(404, "Registo não encontrado nesta empresa.")
    return wfs.run_out(run, w.name)


@router.get("/{wid}/secret")
def reveal_secret(wid: uuid.UUID, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    audit(ctx.db, "workflow_secret_revealed", user_id=ctx.user.id, tenant_id=w.tenant_id, entity="workflow",
          entity_id=w.id)
    return {"secret": wfs.secret_of(w), "header": "X-DX-Signature", "algorithm": "HMAC-SHA256 (sha256=<hex>)"}
