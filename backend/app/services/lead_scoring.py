"""Lead Scoring por regras transparentes (configuráveis por empresa) combinado com a pontuação do agente.

Cada oportunidade aberta recebe 0–100 pontos com o detalhe de cada critério (`Opportunity.score_details`), para que
qualquer pessoa perceba porquê. Quando o Rafael (ou outro agente) envia uma pontuação, ela é combinada com o peso
definido (`agent_weight`). Sem IA generativa: funciona mesmo com o Ollama desligado.
"""
from __future__ import annotations

import copy
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AiSettings,
    Contact,
    Conversation,
    Lead,
    Meeting,
    Message,
    Opportunity,
    OppStatus,
    Proposal,
    Stage,
)

DEFAULT = {
    "enabled": True,
    "agent_weight": 0.5,
    "criteria": {
        "has_email": 10, "has_phone": 10, "consent": 5, "company": 5,
        "budget": 15, "budget_min": 1000, "high_value": 10, "high_value_min": 5000,
        "inbound_messages": 10, "meeting": 20, "proposal": 15,
        "recent_interaction": 10, "stale_interaction": -15, "stage_factor": 0.3,
    },
    "sources": {"referencia": 15, "organico": 8, "google_ads": 8, "meta_ads": 6, "linkedin_ads": 8, "direto": 5,
                "email": 4, "meta_organico": 4, "linkedin_organico": 4},
}
CRITERIA_LABELS = {
    "has_email": "Tem email", "has_phone": "Tem telefone", "consent": "Consentimento de marketing",
    "company": "Empresa identificada", "budget": "Orçamento declarado ≥ mínimo", "high_value": "Valor da oportunidade ≥ mínimo",
    "inbound_messages": "Mensagens recebidas do cliente", "meeting": "Reunião agendada ou realizada",
    "proposal": "Proposta enviada", "recent_interaction": "Interação nos últimos 7 dias",
    "stale_interaction": "Sem interação há mais de 30 dias", "stage_factor": "Probabilidade da fase (fator)",
}
BANDS = [(70, "quente"), (40, "morna"), (0, "fria")]


class ScoringError(ValueError):
    pass


def band(score: int | None) -> str | None:
    if score is None:
        return None
    return next(b for lim, b in BANDS if score >= lim)


def config(db: Session, tenant_id: uuid.UUID) -> dict:
    st = db.get(AiSettings, tenant_id)
    cfg = copy.deepcopy(DEFAULT)
    saved = (st.scoring if st else None) or {}
    for k in ("enabled", "agent_weight"):
        if k in saved:
            cfg[k] = saved[k]
    cfg["criteria"].update({k: v for k, v in (saved.get("criteria") or {}).items() if k in DEFAULT["criteria"]})
    if "sources" in saved:
        cfg["sources"] = dict(saved["sources"])
    return cfg


def validate(cfg: dict) -> dict:
    out = copy.deepcopy(DEFAULT)
    out["enabled"] = bool(cfg.get("enabled", True))
    try:
        w = float(cfg.get("agent_weight", 0.5))
    except (TypeError, ValueError) as e:
        raise ScoringError("Peso do agente inválido.") from e
    if not 0 <= w <= 1:
        raise ScoringError("O peso do agente tem de estar entre 0 e 1.")
    out["agent_weight"] = w
    for k, v in (cfg.get("criteria") or {}).items():
        if k not in DEFAULT["criteria"]:
            raise ScoringError(f"Critério desconhecido: {k}")
        try:
            v = float(v)
        except (TypeError, ValueError) as e:
            raise ScoringError(f"Valor inválido em {CRITERIA_LABELS.get(k, k)}.") from e
        lim = 10_000_000 if k.endswith("_min") else (1 if k == "stage_factor" else 50)
        low = 0 if k.endswith("_min") or k == "stage_factor" else -50
        if not low <= v <= lim:
            raise ScoringError(f"{CRITERIA_LABELS.get(k, k)}: valor fora do intervalo ({low} a {lim}).")
        out["criteria"][k] = v
    src = cfg.get("sources", DEFAULT["sources"]) or {}
    if not isinstance(src, dict) or len(src) > 40:
        raise ScoringError("Pontos por origem inválidos.")
    out["sources"] = {}
    for k, v in src.items():
        try:
            v = float(v)
        except (TypeError, ValueError) as e:
            raise ScoringError(f"Pontos inválidos para a origem {k}.") from e
        if not -50 <= v <= 50:
            raise ScoringError(f"Origem {k}: pontos entre -50 e 50.")
        out["sources"][str(k)[:60]] = v
    return out


def _facts(db: Session, opps: list[Opportunity]) -> dict:
    ids = [o.id for o in opps]
    cids = list({o.contact_id for o in opps})
    inbound = dict(db.execute(select(Conversation.contact_id, func.count(Message.id))
                              .join(Message, Message.conversation_id == Conversation.id)
                              .where(Conversation.contact_id.in_(cids), Message.direction == "in")
                              .group_by(Conversation.contact_id)).all()) if cids else {}
    meetings = set(db.scalars(select(Meeting.opportunity_id).where(Meeting.opportunity_id.in_(ids),
                                                                    Meeting.status.in_(("agendada", "realizada"))))) if ids else set()
    meetings_c = set(db.scalars(select(Meeting.contact_id).where(Meeting.contact_id.in_(cids),
                                                                  Meeting.status.in_(("agendada", "realizada"))))) if cids else set()
    proposals = set(db.scalars(select(Proposal.opportunity_id).where(Proposal.opportunity_id.in_(ids),
                                                                      Proposal.status.in_(("enviada", "aceite"))))) if ids else set()
    budgets: dict = {}
    for oid, b in db.execute(select(Lead.opportunity_id, func.max(Lead.budget)).where(Lead.opportunity_id.in_(ids))
                             .group_by(Lead.opportunity_id)).all() if ids else []:
        budgets[oid] = float(b) if b is not None else None
    return {"inbound": inbound, "meetings": meetings, "meetings_c": meetings_c, "proposals": proposals,
            "budgets": budgets}


def compute(o: Opportunity, c: Contact, st: Stage, facts: dict, cfg: dict, now: datetime) -> tuple[int, dict]:
    cr = cfg["criteria"]
    items: list[dict] = []

    def add(key: str, pts: float, label: str | None = None):
        if pts:
            items.append({"criterio": key, "label": label or CRITERIA_LABELS.get(key, key), "pontos": round(pts, 1)})

    if c.email:
        add("has_email", cr["has_email"])
    if c.phone or c.whatsapp:
        add("has_phone", cr["has_phone"])
    if c.consent_marketing:
        add("consent", cr["consent"])
    if c.company_name or c.company_id:
        add("company", cr["company"])
    src = o.source or c.first_source
    if src and src in cfg["sources"]:
        add("source", cfg["sources"][src], f"Origem: {src}")
    b = facts["budgets"].get(o.id)
    if b is not None and b >= cr["budget_min"]:
        add("budget", cr["budget"])
    if float(o.value or 0) >= cr["high_value_min"] > 0:
        add("high_value", cr["high_value"])
    n_in = facts["inbound"].get(o.contact_id, 0)
    if n_in:
        add("inbound_messages", cr["inbound_messages"] * (1.5 if n_in >= 3 else 1),
            f"Mensagens recebidas do cliente ({n_in})")
    if o.id in facts["meetings"] or o.contact_id in facts["meetings_c"]:
        add("meeting", cr["meeting"])
    if o.id in facts["proposals"]:
        add("proposal", cr["proposal"])
    last = o.last_interaction_at
    if last and (now - last).days <= 7:
        add("recent_interaction", cr["recent_interaction"])
    elif (last or o.created_at) and (now - (last or o.created_at)).days > 30:
        add("stale_interaction", cr["stale_interaction"])
    add("stage_factor", (st.probability or 0) * cr["stage_factor"], f"Fase «{st.name}» ({st.probability}% × {cr['stage_factor']})")
    rules = max(0, min(100, round(sum(i["pontos"] for i in items))))
    agent = (o.score_details or {}).get("agent_score")
    if agent is None:
        q = (o.ai_qualification or {}).get("lead_score")
        try:
            agent = max(0, min(100, int(float(q)))) if q is not None else None
        except (TypeError, ValueError):
            agent = None
    w = cfg["agent_weight"]
    final = round(w * agent + (1 - w) * rules) if isinstance(agent, (int, float)) else rules
    return max(0, min(100, final)), {"rules_score": rules, "agent_score": agent, "agent_weight": w, "items": items,
                                     "band": band(final)}


def recalc(db: Session, tenant_id: uuid.UUID, *, record: bool = True) -> dict:
    """Recalcula as oportunidades abertas da empresa. Regista no histórico as mudanças de banda ou ≥ 10 pontos."""
    from ..audit import activity

    cfg = config(db, tenant_id)
    if not cfg["enabled"]:
        return {"enabled": False, "updated": 0, "total": 0}
    now = datetime.now(UTC)
    rows = db.execute(select(Opportunity, Contact, Stage).join(Contact, Contact.id == Opportunity.contact_id)
                      .join(Stage, Stage.id == Opportunity.stage_id)
                      .where(Opportunity.tenant_id == tenant_id, Opportunity.status == OppStatus.open)).all()
    updated = 0
    for i in range(0, len(rows), 500):
        batch = rows[i: i + 500]
        facts = _facts(db, [o for o, _, _ in batch])
        for o, c, st in batch:
            score, det = compute(o, c, st, facts, cfg, now)
            old = o.lead_score
            details_changed = {k: v for k, v in (o.score_details or {}).items() if k != "computed_at"} != det
            if old == score and not details_changed:
                continue
            o.score_details = {**det, "computed_at": now.isoformat()}
            o.score_updated_at = now
            if old != score:
                o.lead_score = score
                updated += 1
                if record and (old is None or abs(score - old) >= 10 or band(old) != band(score)):
                    activity(db, "score_changed", tenant_id=tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                             data={"from": old, "to": score, "band": band(score), "by": "regras"}, is_demo=o.is_demo)
    return {"enabled": True, "updated": updated, "total": len(rows)}


def run_all() -> int:
    """Worker: recalcula todas as empresas com o módulo de IA."""
    from ..db import new_session, set_rls
    from ..models import Tenant
    from .modules import tenant_has

    db = new_session()
    n = 0
    try:
        with db.begin():
            set_rls(db, bypass=True)
            tids = db.scalars(select(Tenant.id).where(Tenant.archived.is_(False))).all()
        for tid in tids:
            with db.begin():
                set_rls(db, bypass=True)
                if not tenant_has(db, tid, "ia"):
                    continue
                set_rls(db, tenant_ids=[tid])
                n += recalc(db, tid)["updated"]
    finally:
        db.close()
    return n


def distribution(db: Session, tenant_id: uuid.UUID) -> dict:
    rows = db.execute(select(Opportunity.lead_score).where(Opportunity.tenant_id == tenant_id,
                                                           Opportunity.status == OppStatus.open)).scalars().all()
    buckets = [{"faixa": f"{i}-{i + 9}", "total": 0} for i in range(0, 100, 10)]
    bands = {"quente": 0, "morna": 0, "fria": 0, "sem": 0}
    for s in rows:
        if s is None:
            bands["sem"] += 1
            continue
        buckets[min(9, s // 10)]["total"] += 1
        bands[band(s)] += 1
    return {"buckets": buckets, "bands": bands, "total": len(rows)}
