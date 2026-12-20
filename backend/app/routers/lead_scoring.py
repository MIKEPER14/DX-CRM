"""Lead Scoring: regras configuráveis por empresa, recálculo e detalhe da pontuação."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import AiSettings, Contact, Opportunity, OppStatus, Stage
from ..services import lead_scoring as ls
from ..services.access import filter_opportunities

router = APIRouter(prefix="/lead-scoring", tags=["Lead Scoring"])


@router.get("/config")
def get_config(ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    return {"config": ls.config(ctx.db, tid), "defaults": ls.DEFAULT, "labels": ls.CRITERIA_LABELS,
            "bands": [{"min": lim, "name": b} for lim, b in ls.BANDS]}


@router.put("/config")
def save_config(body: dict, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    try:
        cfg = ls.validate(body)
    except ls.ScoringError as e:
        raise HTTPException(422, str(e)) from e
    s = ctx.db.get(AiSettings, tid)
    if not s:
        s = AiSettings(tenant_id=tid, enabled=True, allow_external=False)
        ctx.db.add(s)
    s.scoring, s.updated_by = cfg, ctx.user.id
    audit(ctx.db, "lead_scoring_config", user_id=ctx.user.id, tenant_id=tid, entity="ai_settings")
    ctx.db.flush()
    return {"config": cfg, **ls.recalc(ctx.db, tid)}


@router.post("/recalculate")
def recalculate(ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    return ls.recalc(ctx.db, tid)


@router.get("/overview")
def overview(ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    q = filter_opportunities(ctx, select(Opportunity, Contact, Stage).join(Contact, Contact.id == Opportunity.contact_id)
                             .join(Stage, Stage.id == Opportunity.stage_id)
                             .where(Opportunity.tenant_id == tid, Opportunity.status == OppStatus.open,
                                    Opportunity.lead_score.is_not(None)))
    from ..models import Role

    if ctx.user.role == Role.sales:
        q = q.where((Opportunity.owner_id == ctx.user.id) | Opportunity.owner_id.is_(None))
    top = ctx.db.execute(q.order_by(Opportunity.lead_score.desc(), Opportunity.value.desc()).limit(25)).all()
    return {"distribution": ls.distribution(ctx.db, tid), "enabled": ls.config(ctx.db, tid)["enabled"],
            "top": [{"id": str(o.id), "title": o.title, "contact": c.full_name, "contact_id": str(c.id),
                     "stage": st.name, "value": float(o.value or 0), "lead_score": o.lead_score,
                     "band": ls.band(o.lead_score), "details": o.score_details or {},
                     "updated_at": o.score_updated_at.isoformat() if o.score_updated_at else None}
                    for o, c, st in top]}


@router.get("/opportunities/{oid}")
def opportunity_score(oid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    from .opportunities import get_opportunity

    o = get_opportunity(ctx, oid)
    return {"lead_score": o.lead_score, "band": ls.band(o.lead_score), "details": o.score_details or {}}
