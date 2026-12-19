import uuid

from sqlalchemy.orm import Session

from ..models import Milestone, Pipeline, Stage, StageKind

DEFAULT_STAGES = [
    # nome, cor, tipo, marco, probabilidade, dias máx., campos obrigatórios
    ("Nova Lead", "#FF6600", StageKind.open, None, 5, 1, []),
    ("Por Contactar", "#F59E0B", StageKind.open, None, 10, 2, []),
    ("Contactada", "#EAB308", StageKind.open, Milestone.contacted, 15, 5, []),
    ("Em Qualificação", "#A3A3A3", StageKind.open, None, 20, 7, []),
    ("Lead Qualificada", "#84CC16", StageKind.open, Milestone.qualified, 30, 7, []),
    ("Reunião Agendada", "#22C55E", StageKind.open, Milestone.meeting, 45, 10, ["next_action_at"]),
    ("Proposta Enviada", "#14B8A6", StageKind.open, Milestone.proposal, 60, 14, ["value"]),
    ("Em Negociação", "#8B5CF6", StageKind.open, Milestone.negotiation, 75, 21, ["value"]),
    ("Negócio Ganho", "#16A34A", StageKind.won, None, 100, None, ["value"]),
    ("Negócio Perdido", "#DC2626", StageKind.lost, None, 0, None, ["lost_reason"]),
]

DEFAULT_LOSS_REASONS = [
    "Preço",
    "Sem orçamento",
    "Escolheu a concorrência",
    "Sem resposta",
    "Timing inadequado",
    "Não qualificada",
    "Outro",
]

DEFAULT_CARD_FIELDS = [
    "company",
    "value",
    "owner",
    "source",
    "lead_score",
    "tags",
    "priority",
    "next_action",
    "days_in_stage",
]

# Campos que podem ser exigidos ao entrar numa fase.
REQUIRABLE_FIELDS = {
    "value": "Valor potencial",
    "owner_id": "Comercial responsável",
    "email": "Email",
    "phone": "Telefone",
    "next_action": "Próxima ação",
    "next_action_at": "Data da próxima ação",
    "expected_close_date": "Data prevista de fecho",
    "lost_reason": "Motivo de perda",
}


def create_pipeline(
    db: Session,
    tenant_id: uuid.UUID,
    name: str,
    *,
    is_default: bool = False,
    stages=None,
    is_demo: bool = False,
) -> Pipeline:
    p = Pipeline(
        tenant_id=tenant_id,
        name=name,
        is_default=is_default,
        card_fields=list(DEFAULT_CARD_FIELDS),
        is_demo=is_demo,
    )
    db.add(p)
    db.flush()
    for i, (sname, color, kind, milestone, prob, max_days, req) in enumerate(stages or DEFAULT_STAGES):
        db.add(
            Stage(
                tenant_id=tenant_id,
                pipeline_id=p.id,
                name=sname,
                color=color,
                position=i,
                kind=kind,
                milestone=milestone,
                probability=prob,
                max_days=max_days,
                required_fields=list(req),
                loss_reasons=list(DEFAULT_LOSS_REASONS) if kind == StageKind.lost else [],
            )
        )
    db.flush()
    db.refresh(p)
    return p
