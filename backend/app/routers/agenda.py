"""Tarefas, lembretes e reuniões (calendário).

Regras de visibilidade: administradores e consulta veem tudo na empresa ativa; comerciais veem o que lhes está
atribuído, o que criaram e o que não tem responsável. As ligações a contactos e oportunidades respeitam as mesmas
regras de acesso das fichas (incluindo permissões por funil).
"""
import calendar
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Select, func, or_, select

from ..audit import activity, audit
from ..config import get_settings
from ..deps import ADMIN_ROLES, Ctx, get_ctx, writer
from ..models import Contact, Meeting, Opportunity, Role, Task, User
from .leads import _get_contact
from .opportunities import get_opportunity, owners_map

router = APIRouter(tags=["Tarefas e reuniões"])

TASK_TYPES = ("tarefa", "chamada", "email", "lembrete")
PRIORITIES = ("baixa", "media", "alta")
TASK_STATUSES = ("pendente", "concluida", "cancelada")
RECURRENCES = ("daily", "weekly", "monthly")
MEETING_STATUSES = ("agendada", "realizada", "cancelada", "falta")
MAX_RANGE_DAYS = 400


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _now() -> datetime:
    return datetime.now(_tz())


def _iso(v):
    return v.isoformat() if v else None


def _aware(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        return v.replace(tzinfo=_tz())
    return v


def _range(date_from: date | None, date_to: date | None) -> tuple[datetime, datetime] | None:
    if not date_from and not date_to:
        return None
    if not (date_from and date_to):
        raise HTTPException(422, "Indique a data inicial e a data final.")
    if date_to < date_from:
        raise HTTPException(422, "A data final tem de ser igual ou posterior à data inicial.")
    if (date_to - date_from).days > MAX_RANGE_DAYS:
        raise HTTPException(422, "Período demasiado longo.")
    tz = _tz()
    return datetime.combine(date_from, time.min, tz), datetime.combine(date_to + timedelta(days=1), time.min, tz)


def _visible(ctx: Ctx, q: Select, model) -> Select:
    if ctx.active_tenant_id:
        q = q.where(model.tenant_id == ctx.active_tenant_id)
    if ctx.user.role == Role.sales:
        q = q.where(or_(model.owner_id == ctx.user.id, model.owner_id.is_(None), model.created_by == ctx.user.id))
        # Ligações a oportunidades de funis restritos ou de outros comerciais ficam ocultas.
        q = q.where(or_(model.opportunity_id.is_(None), model.opportunity_id.in_(_visible_opp_ids(ctx))))
    return q


def _visible_opp_ids(ctx: Ctx):
    from .opportunities import scope_opportunities

    return scope_opportunities(ctx, select(Opportunity.id))


def _validate_owner(ctx: Ctx, tenant_id: uuid.UUID, owner_id: uuid.UUID | None) -> uuid.UUID | None:
    if owner_id is None or owner_id == ctx.user.id:
        return owner_id
    if ctx.user.role == Role.sales:
        raise HTTPException(403, "Os comerciais só podem atribuir tarefas e reuniões a si próprios.")
    u = ctx.db.get(User, owner_id)
    if not u or not u.is_active or u.tenant_id != tenant_id:
        raise HTTPException(422, "Responsável inválido para esta empresa.")
    return owner_id


def _resolve_links(ctx: Ctx, contact_id: uuid.UUID | None, opportunity_id: uuid.UUID | None):
    contact = _get_contact(ctx, contact_id) if contact_id else None
    opp = get_opportunity(ctx, opportunity_id) if opportunity_id else None
    if opp and contact and opp.contact_id != contact.id:
        raise HTTPException(422, "A oportunidade não pertence a este contacto.")
    if opp and not contact:
        contact = ctx.db.get(Contact, opp.contact_id)
    return contact, opp


def _names(ctx: Ctx, rows) -> tuple[dict, dict, dict]:
    owners = owners_map(ctx)
    cids = {r.contact_id for r in rows if r.contact_id}
    oids = {r.opportunity_id for r in rows if r.opportunity_id}
    contacts = {c.id: c.full_name for c in ctx.db.scalars(select(Contact).where(Contact.id.in_(cids)))} if cids else {}
    opps = (
        {i: t for i, t in ctx.db.execute(select(Opportunity.id, Opportunity.title).where(Opportunity.id.in_(oids)))}
        if oids else {}
    )
    return owners, contacts, opps


def _can_edit(ctx: Ctx, obj) -> None:
    if ctx.user.role in ADMIN_ROLES:
        return
    if obj.owner_id in (None, ctx.user.id) or obj.created_by == ctx.user.id:
        return
    raise HTTPException(403, "Só pode alterar tarefas e reuniões atribuídas a si.")


# ---------------------------------------------------------------- Tarefas


def task_out(t: Task, owners: dict, contacts: dict, opps: dict, now: datetime | None = None) -> dict:
    now = now or _now()
    return {
        "id": str(t.id),
        "title": t.title,
        "description": t.description,
        "type": t.type,
        "priority": t.priority,
        "status": t.status,
        "due_at": _iso(t.due_at),
        "overdue": bool(t.status == "pendente" and t.due_at and t.due_at < now),
        "owner_id": str(t.owner_id) if t.owner_id else None,
        "owner_name": owners.get(t.owner_id) if t.owner_id else None,
        "contact_id": str(t.contact_id) if t.contact_id else None,
        "contact_name": contacts.get(t.contact_id) if t.contact_id else None,
        "opportunity_id": str(t.opportunity_id) if t.opportunity_id else None,
        "opportunity_title": opps.get(t.opportunity_id) if t.opportunity_id else None,
        "recurrence": t.recurrence,
        "recurrence_until": _iso(t.recurrence_until),
        "completed_at": _iso(t.completed_at),
        "is_demo": t.is_demo,
        "created_at": _iso(t.created_at),
    }


def _tasks_out(ctx: Ctx, rows: list[Task]) -> list[dict]:
    owners, contacts, opps = _names(ctx, rows)
    now = _now()
    return [task_out(t, owners, contacts, opps, now) for t in rows]


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    type: str = "tarefa"
    priority: str = "media"
    due_at: datetime | None = None
    owner_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    recurrence: str | None = None
    recurrence_until: date | None = None

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in TASK_TYPES:
            raise ValueError("Tipo de tarefa inválido.")
        return v

    @field_validator("priority")
    @classmethod
    def _prio(cls, v):
        if v not in PRIORITIES:
            raise ValueError("Prioridade inválida.")
        return v

    @field_validator("recurrence")
    @classmethod
    def _rec(cls, v):
        if v not in (None, *RECURRENCES):
            raise ValueError("Recorrência inválida.")
        return v

    @model_validator(mode="after")
    def _rec_needs_due(self):
        if self.recurrence and not self.due_at:
            raise ValueError("Uma tarefa recorrente precisa de data limite.")
        return self


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    type: str | None = None
    priority: str | None = None
    due_at: datetime | None = None
    clear_due: bool = False
    owner_id: uuid.UUID | None = None
    clear_owner: bool = False
    status: str | None = None
    recurrence: str | None = None
    clear_recurrence: bool = False
    recurrence_until: date | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.type is not None and self.type not in TASK_TYPES:
            raise ValueError("Tipo de tarefa inválido.")
        if self.priority is not None and self.priority not in PRIORITIES:
            raise ValueError("Prioridade inválida.")
        if self.status is not None and self.status not in TASK_STATUSES:
            raise ValueError("Estado inválido.")
        if self.recurrence is not None and self.recurrence not in RECURRENCES:
            raise ValueError("Recorrência inválida.")
        return self


def next_occurrence(due: datetime, rule: str) -> datetime:
    """Próxima ocorrência mantendo a hora local (Europe/Lisbon), mesmo com mudança de hora."""
    tz = _tz()
    local = due.astimezone(tz).replace(tzinfo=None)
    if rule == "daily":
        nxt = local + timedelta(days=1)
    elif rule == "weekly":
        nxt = local + timedelta(days=7)
    else:
        y, mth = (local.year + (local.month // 12), local.month % 12 + 1)
        nxt = local.replace(year=y, month=mth, day=min(local.day, calendar.monthrange(y, mth)[1]))
    return nxt.replace(tzinfo=tz)


def _get_task(ctx: Ctx, tid: uuid.UUID) -> Task:
    t = ctx.db.scalar(_visible(ctx, select(Task).where(Task.id == tid), Task))
    if not t:
        raise HTTPException(404, "Tarefa não encontrada.")
    return t


@router.get("/tasks")
def list_tasks(
    scope: str = Query("all", pattern="^(all|mine)$"),
    status: str | None = Query(None, pattern="^(pendente|concluida|cancelada)$"),
    due: str | None = Query(None, pattern="^(overdue|today|week|none)$"),
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    ctx: Ctx = Depends(get_ctx),
):
    now = _now()
    base = _visible(ctx, select(Task), Task)
    q = base
    if scope == "mine":
        q = q.where(Task.owner_id == ctx.user.id)
    if status:
        q = q.where(Task.status == status)
    if contact_id:
        q = q.where(Task.contact_id == contact_id)
    if opportunity_id:
        q = q.where(Task.opportunity_id == opportunity_id)
    if owner_id:
        q = q.where(Task.owner_id == owner_id)
    if search:
        q = q.where(Task.title.ilike(f"%{search.strip()}%"))
    today_start = datetime.combine(now.date(), time.min, _tz())
    today_end = today_start + timedelta(days=1)
    if due == "overdue":
        q = q.where(Task.status == "pendente", Task.due_at < now)
    elif due == "today":
        q = q.where(Task.due_at >= today_start, Task.due_at < today_end)
    elif due == "week":
        q = q.where(Task.due_at >= today_start, Task.due_at < today_start + timedelta(days=7))
    elif due == "none":
        q = q.where(Task.due_at.is_(None))
    if r := _range(date_from, date_to):
        q = q.where(Task.due_at >= r[0], Task.due_at < r[1])

    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    order = (Task.status != "pendente", Task.due_at.is_(None), Task.due_at, Task.created_at)
    rows = list(ctx.db.scalars(q.order_by(*order).offset((page - 1) * page_size).limit(page_size)))

    mine_base = base.where(Task.owner_id == ctx.user.id) if scope == "mine" else base
    pending = mine_base.where(Task.status == "pendente").subquery()
    overdue, today, open_ = ctx.db.execute(
        select(
            func.count().filter(pending.c.due_at < now),
            func.count().filter(pending.c.due_at >= today_start, pending.c.due_at < today_end),
            func.count(),
        ).select_from(pending)
    ).one()
    return {
        "items": _tasks_out(ctx, rows),
        "total": total,
        "page": page,
        "page_size": page_size,
        "counts": {"overdue": overdue, "today": today, "open": open_},
    }


@router.post("/tasks", status_code=201)
def create_task(body: TaskIn, ctx: Ctx = Depends(writer)):
    tenant_id = ctx.require_tenant()
    contact, opp = _resolve_links(ctx, body.contact_id, body.opportunity_id)
    owner_id = body.owner_id if body.owner_id else (ctx.user.id if ctx.user.role == Role.sales else None)
    t = Task(
        tenant_id=tenant_id,
        title=body.title.strip(),
        description=body.description,
        type=body.type,
        priority=body.priority,
        due_at=_aware(body.due_at),
        owner_id=_validate_owner(ctx, tenant_id, owner_id),
        contact_id=contact.id if contact else None,
        opportunity_id=opp.id if opp else None,
        recurrence=body.recurrence,
        recurrence_until=body.recurrence_until,
        created_by=ctx.user.id,
        status="pendente",
    )
    ctx.db.add(t)
    ctx.db.flush()
    if contact:
        activity(ctx.db, "task_created", tenant_id=tenant_id, contact_id=contact.id,
                 opportunity_id=opp.id if opp else None, user_id=ctx.user.id,
                 data={"task_id": str(t.id), "title": t.title, "due_at": _iso(t.due_at)})
    return _tasks_out(ctx, [t])[0]


@router.patch("/tasks/{tid}")
def update_task(tid: uuid.UUID, body: TaskUpdate, ctx: Ctx = Depends(writer)):
    t = _get_task(ctx, tid)
    _can_edit(ctx, t)
    data = body.model_dump(exclude_unset=True)
    for k in ("title", "description", "type", "priority", "recurrence_until"):
        if k in data and data[k] is not None:
            setattr(t, k, data[k].strip() if k == "title" else data[k])
    if "description" in data and data["description"] is None:
        t.description = None
    if body.due_at is not None:
        t.due_at = _aware(body.due_at)
    if body.clear_due:
        t.due_at = None
    if body.owner_id is not None:
        t.owner_id = _validate_owner(ctx, t.tenant_id, body.owner_id)
    if body.clear_owner:
        t.owner_id = None
    if body.recurrence is not None:
        t.recurrence = body.recurrence
    if body.clear_recurrence:
        t.recurrence, t.recurrence_until = None, None
    if t.recurrence and not t.due_at:
        raise HTTPException(422, "Uma tarefa recorrente precisa de data limite.")
    if body.status is not None and body.status != t.status:
        if body.status == "concluida":
            return complete_task(tid, ctx)
        t.status = body.status
        t.completed_at, t.completed_by = None, None
    ctx.db.flush()
    return _tasks_out(ctx, [t])[0]


@router.post("/tasks/{tid}/complete")
def complete_task(tid: uuid.UUID, ctx: Ctx = Depends(writer)):
    t = _get_task(ctx, tid)
    _can_edit(ctx, t)
    if t.status == "concluida":
        raise HTTPException(409, "A tarefa já está concluída.")
    t.status = "concluida"
    t.completed_at = _now()
    t.completed_by = ctx.user.id
    nxt = None
    if t.recurrence and t.due_at:
        due = next_occurrence(t.due_at, t.recurrence)
        if not t.recurrence_until or due.astimezone(_tz()).date() <= t.recurrence_until:
            nxt = Task(
                tenant_id=t.tenant_id, title=t.title, description=t.description, type=t.type, priority=t.priority,
                due_at=due, owner_id=t.owner_id, contact_id=t.contact_id, opportunity_id=t.opportunity_id,
                recurrence=t.recurrence, recurrence_until=t.recurrence_until, created_by=ctx.user.id,
                status="pendente", is_demo=t.is_demo,
            )
            ctx.db.add(nxt)
    ctx.db.flush()
    if t.contact_id:
        activity(ctx.db, "task_completed", tenant_id=t.tenant_id, contact_id=t.contact_id,
                 opportunity_id=t.opportunity_id, user_id=ctx.user.id,
                 data={"task_id": str(t.id), "title": t.title})
    out = _tasks_out(ctx, [t] + ([nxt] if nxt else []))
    return {**out[0], "next": out[1] if nxt else None}


@router.delete("/tasks/{tid}")
def delete_task(tid: uuid.UUID, ctx: Ctx = Depends(writer)):
    t = _get_task(ctx, tid)
    _can_edit(ctx, t)
    audit(ctx.db, "task_deleted", user_id=ctx.user.id, tenant_id=t.tenant_id, entity="task", entity_id=t.id,
          data={"title": t.title})
    ctx.db.delete(t)
    return {"ok": True}


# ---------------------------------------------------------------- Reuniões


def meeting_out(mt: Meeting, owners: dict, contacts: dict, opps: dict) -> dict:
    return {
        "id": str(mt.id),
        "title": mt.title,
        "description": mt.description,
        "location": mt.location,
        "meeting_url": mt.meeting_url,
        "starts_at": _iso(mt.starts_at),
        "ends_at": _iso(mt.ends_at),
        "status": mt.status,
        "outcome": mt.outcome,
        "owner_id": str(mt.owner_id) if mt.owner_id else None,
        "owner_name": owners.get(mt.owner_id) if mt.owner_id else None,
        "contact_id": str(mt.contact_id) if mt.contact_id else None,
        "contact_name": contacts.get(mt.contact_id) if mt.contact_id else None,
        "opportunity_id": str(mt.opportunity_id) if mt.opportunity_id else None,
        "opportunity_title": opps.get(mt.opportunity_id) if mt.opportunity_id else None,
        "is_demo": mt.is_demo,
        "created_at": _iso(mt.created_at),
    }


def _meetings_out(ctx: Ctx, rows: list[Meeting]) -> list[dict]:
    owners, contacts, opps = _names(ctx, rows)
    return [meeting_out(mt, owners, contacts, opps) for mt in rows]


def _check_url(v: str | None) -> str | None:
    if v and not v.lower().startswith(("https://", "http://")):
        raise ValueError("A ligação tem de começar por http:// ou https://.")
    return v or None


class MeetingIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    location: str | None = Field(default=None, max_length=300)
    meeting_url: str | None = Field(default=None, max_length=500)
    starts_at: datetime
    ends_at: datetime
    owner_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None

    @field_validator("meeting_url")
    @classmethod
    def _url(cls, v):
        return _check_url(v)

    @model_validator(mode="after")
    def _times(self):
        if _aware(self.ends_at) <= _aware(self.starts_at):
            raise ValueError("A hora de fim tem de ser posterior à hora de início.")
        if _aware(self.ends_at) - _aware(self.starts_at) > timedelta(hours=24):
            raise ValueError("Uma reunião não pode durar mais de 24 horas.")
        return self


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    location: str | None = Field(default=None, max_length=300)
    meeting_url: str | None = Field(default=None, max_length=500)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    status: str | None = None
    outcome: str | None = Field(default=None, max_length=10000)
    owner_id: uuid.UUID | None = None
    clear_owner: bool = False

    @field_validator("meeting_url")
    @classmethod
    def _url(cls, v):
        return _check_url(v)

    @field_validator("status")
    @classmethod
    def _st(cls, v):
        if v is not None and v not in MEETING_STATUSES:
            raise ValueError("Estado inválido.")
        return v


def _get_meeting(ctx: Ctx, mid: uuid.UUID) -> Meeting:
    mt = ctx.db.scalar(_visible(ctx, select(Meeting).where(Meeting.id == mid), Meeting))
    if not mt:
        raise HTTPException(404, "Reunião não encontrada.")
    return mt


@router.get("/meetings")
def list_meetings(
    date_from: date | None = None,
    date_to: date | None = None,
    status: str | None = Query(None, pattern="^(agendada|realizada|cancelada|falta)$"),
    scope: str = Query("all", pattern="^(all|mine)$"),
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    limit: int = Query(500, ge=1, le=1000),
    ctx: Ctx = Depends(get_ctx),
):
    q = _visible(ctx, select(Meeting), Meeting)
    if r := _range(date_from, date_to):
        q = q.where(Meeting.starts_at < r[1], Meeting.ends_at > r[0])
    if status:
        q = q.where(Meeting.status == status)
    if scope == "mine":
        q = q.where(Meeting.owner_id == ctx.user.id)
    if contact_id:
        q = q.where(Meeting.contact_id == contact_id)
    if opportunity_id:
        q = q.where(Meeting.opportunity_id == opportunity_id)
    if owner_id:
        q = q.where(Meeting.owner_id == owner_id)
    rows = list(ctx.db.scalars(q.order_by(Meeting.starts_at).limit(limit)))
    return _meetings_out(ctx, rows)


@router.post("/meetings", status_code=201)
def create_meeting(body: MeetingIn, ctx: Ctx = Depends(writer)):
    tenant_id = ctx.require_tenant()
    contact, opp = _resolve_links(ctx, body.contact_id, body.opportunity_id)
    owner_id = body.owner_id or ctx.user.id
    mt = Meeting(
        tenant_id=tenant_id,
        title=body.title.strip(),
        description=body.description,
        location=body.location,
        meeting_url=body.meeting_url,
        starts_at=_aware(body.starts_at),
        ends_at=_aware(body.ends_at),
        owner_id=_validate_owner(ctx, tenant_id, owner_id),
        contact_id=contact.id if contact else None,
        opportunity_id=opp.id if opp else None,
        created_by=ctx.user.id,
        status="agendada",
    )
    ctx.db.add(mt)
    ctx.db.flush()
    if contact:
        activity(ctx.db, "meeting_scheduled", tenant_id=tenant_id, contact_id=contact.id,
                 opportunity_id=opp.id if opp else None, user_id=ctx.user.id,
                 data={"meeting_id": str(mt.id), "title": mt.title, "starts_at": _iso(mt.starts_at)})
    return _meetings_out(ctx, [mt])[0]


@router.patch("/meetings/{mid}")
def update_meeting(mid: uuid.UUID, body: MeetingUpdate, ctx: Ctx = Depends(writer)):
    mt = _get_meeting(ctx, mid)
    _can_edit(ctx, mt)
    data = body.model_dump(exclude_unset=True)
    for k in ("title", "description", "location", "meeting_url", "outcome"):
        if k in data:
            setattr(mt, k, data[k].strip() if (k == "title" and data[k]) else data[k])
    if not mt.title:
        raise HTTPException(422, "O título é obrigatório.")
    if body.starts_at is not None:
        mt.starts_at = _aware(body.starts_at)
    if body.ends_at is not None:
        mt.ends_at = _aware(body.ends_at)
    if mt.ends_at <= mt.starts_at:
        raise HTTPException(422, "A hora de fim tem de ser posterior à hora de início.")
    old_owner = mt.owner_id
    if body.owner_id is not None:
        mt.owner_id = _validate_owner(ctx, mt.tenant_id, body.owner_id)
    if body.clear_owner:
        mt.owner_id = None
    if mt.owner_id != old_owner and mt.external_refs:
        # O evento estava no calendário do responsável anterior: retirá-lo; o novo responsável recebe-o na
        # próxima sincronização (se tiver o calendário ligado).
        from ..services.calendar_sync import remove_from_calendars

        remove_from_calendars(ctx.db, mt, owner_id=old_owner)
    if body.status is not None and body.status != mt.status:
        old, mt.status = mt.status, body.status
        if mt.contact_id:
            activity(ctx.db, "meeting_status", tenant_id=mt.tenant_id, contact_id=mt.contact_id,
                     opportunity_id=mt.opportunity_id, user_id=ctx.user.id,
                     data={"meeting_id": str(mt.id), "title": mt.title, "from": old, "to": mt.status})
    ctx.db.flush()
    return _meetings_out(ctx, [mt])[0]


@router.delete("/meetings/{mid}")
def delete_meeting(mid: uuid.UUID, ctx: Ctx = Depends(writer)):
    mt = _get_meeting(ctx, mid)
    _can_edit(ctx, mt)
    audit(ctx.db, "meeting_deleted", user_id=ctx.user.id, tenant_id=mt.tenant_id, entity="meeting",
          entity_id=mt.id, data={"title": mt.title})
    if mt.external_refs:
        from ..services.calendar_sync import remove_from_calendars

        remove_from_calendars(ctx.db, mt)
    ctx.db.delete(mt)
    return {"ok": True}


def _ics_text(v: str | None) -> str:
    return (v or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _ics_fold(line: str) -> str:
    out, cur = [], line
    while len(cur.encode()) > 74:
        cut = 74
        while len(cur[:cut].encode()) > 74:
            cut -= 1
        out.append(cur[:cut])
        cur = " " + cur[cut:]
    out.append(cur)
    return "\r\n".join(out)


@router.get("/meetings/{mid}/ics")
def meeting_ics(mid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    """Ficheiro iCalendar (.ics) para adicionar a reunião ao Google Calendar, Outlook ou Apple Calendar."""
    mt = _get_meeting(ctx, mid)
    fmt = "%Y%m%dT%H%M%SZ"
    utc = ZoneInfo("UTC")
    desc = "\n".join(x for x in [mt.description, mt.meeting_url] if x)
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Digital Xperience//DX-CRM//PT", "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:{mt.id}@dx-crm",
        f"DTSTAMP:{datetime.now(utc).strftime(fmt)}",
        f"DTSTART:{mt.starts_at.astimezone(utc).strftime(fmt)}",
        f"DTEND:{mt.ends_at.astimezone(utc).strftime(fmt)}",
        f"SUMMARY:{_ics_text(mt.title)}",
    ]
    if desc:
        lines.append(f"DESCRIPTION:{_ics_text(desc)}")
    if mt.location:
        lines.append(f"LOCATION:{_ics_text(mt.location)}")
    if mt.meeting_url:
        lines.append(f"URL:{mt.meeting_url}")
    lines.append("STATUS:" + ("CANCELLED" if mt.status == "cancelada" else "CONFIRMED"))
    lines += ["END:VEVENT", "END:VCALENDAR"]
    body = "\r\n".join(_ics_fold(x) for x in lines) + "\r\n"
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="reuniao.ics"'})
