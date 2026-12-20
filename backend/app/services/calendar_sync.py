"""Sincronização das reuniões do CRM com o Google Calendar e o Outlook de cada utilizador (CRM → calendário).

Cada comercial liga o seu próprio calendário. Os eventos são criados SEM convidados, para nunca enviar convites ou
emails a contactos; reuniões canceladas no CRM são apagadas do calendário.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Contact, IntegrationConnection, Meeting
from .oauth import access_token
from .platform_http import PlatformError, request
from .modules import tenant_has

GCAL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GRAPH = "https://graph.microsoft.com/v1.0/me/events"


def _text(db: Session, m: Meeting) -> str:
    parts = [m.description or ""]
    if m.contact_id and (c := db.get(Contact, m.contact_id)):
        parts.append(f"Contacto: {c.full_name}")
    if m.meeting_url:
        parts.append(f"Ligação: {m.meeting_url}")
    parts.append("Criado no DX-CRM — altere a reunião no CRM para manter o calendário atualizado.")
    return "\n".join(p for p in parts if p)


def _push_google(db: Session, token: str, m: Meeting) -> None:
    auth = {"Authorization": f"Bearer {token}"}
    ev_id = (m.external_refs or {}).get("google")
    if m.status == "cancelada":
        if ev_id:
            try:
                request("DELETE", f"{GCAL}/{ev_id}", headers=auth, params={"sendUpdates": "none"})
            except PlatformError as e:
                if e.status not in (404, 410):
                    raise
            m.external_refs = {k: v for k, v in (m.external_refs or {}).items() if k != "google"}
        return
    body = {"summary": m.title, "description": _text(db, m), "location": m.location or None,
            "start": {"dateTime": m.starts_at.astimezone(UTC).isoformat(), "timeZone": "Europe/Lisbon"},
            "end": {"dateTime": m.ends_at.astimezone(UTC).isoformat(), "timeZone": "Europe/Lisbon"}}
    body = {k: v for k, v in body.items() if v is not None}
    if ev_id:
        try:
            request("PATCH", f"{GCAL}/{ev_id}", headers=auth, params={"sendUpdates": "none"}, json=body)
            return
        except PlatformError as e:
            if e.status not in (404, 410):
                raise
    d = request("POST", GCAL, headers=auth, params={"sendUpdates": "none"}, json=body)
    m.external_refs = {**(m.external_refs or {}), "google": d["id"]}


def _push_microsoft(db: Session, token: str, m: Meeting) -> None:
    auth = {"Authorization": f"Bearer {token}"}
    ev_id = (m.external_refs or {}).get("microsoft")
    if m.status == "cancelada":
        if ev_id:
            try:
                request("DELETE", f"{GRAPH}/{ev_id}", headers=auth)
            except PlatformError as e:
                if e.status != 404:
                    raise
            m.external_refs = {k: v for k, v in (m.external_refs or {}).items() if k != "microsoft"}
        return
    fmt = "%Y-%m-%dT%H:%M:%S"
    body = {"subject": m.title, "body": {"contentType": "text", "content": _text(db, m)},
            "start": {"dateTime": m.starts_at.astimezone(UTC).strftime(fmt), "timeZone": "UTC"},
            "end": {"dateTime": m.ends_at.astimezone(UTC).strftime(fmt), "timeZone": "UTC"}}
    if m.location:
        body["location"] = {"displayName": m.location}
    if ev_id:
        try:
            request("PATCH", f"{GRAPH}/{ev_id}", headers=auth, json=body)
            return
        except PlatformError as e:
            if e.status != 404:
                raise
    d = request("POST", GRAPH, headers=auth, json=body)
    m.external_refs = {**(m.external_refs or {}), "microsoft": d["id"]}


PUSH = {"google": _push_google, "microsoft": _push_microsoft}


def sync_calendars(db: Session, tenant_id=None, user_id=None, limit: int = 200) -> dict:
    """Envia para os calendários ligados as reuniões novas ou alteradas (dos últimos 7 dias em diante)."""
    q = select(IntegrationConnection).where(IntegrationConnection.purpose == "calendar",
                                            IntegrationConnection.status == "active")
    if tenant_id:
        q = q.where(IntegrationConnection.tenant_id == tenant_id)
    if user_id:
        q = q.where(IntegrationConnection.user_id == user_id)
    counts = {"synced": 0, "errors": 0}
    for conn in db.scalars(q).all():
        if not tenant_has(db, conn.tenant_id, "tarefas"):
            continue
        meetings = db.scalars(select(Meeting).where(
            Meeting.tenant_id == conn.tenant_id, Meeting.owner_id == conn.user_id, Meeting.is_demo.is_(False),
            Meeting.starts_at >= datetime.now(UTC) - timedelta(days=7),
            or_(Meeting.calendar_synced_at.is_(None), Meeting.updated_at > Meeting.calendar_synced_at),
        ).order_by(Meeting.starts_at).limit(limit)).all()
        if not meetings:
            continue
        try:
            token = access_token(db, conn)
        except PlatformError:
            counts["errors"] += 1
            continue
        for m in meetings:
            try:
                PUSH[conn.provider](db, token, m)
            except PlatformError as e:
                conn.last_error = f"{m.title}: {e}"[:500]
                counts["errors"] += 1
                if e.auth:
                    conn.status = "error"
                    break
                continue
            now = datetime.now(UTC)
            # updated_at = calendar_synced_at: a própria sincronização não conta como alteração da reunião.
            m.calendar_synced_at = now
            m.updated_at = now
            counts["synced"] += 1
        db.flush()
    return counts


def remove_from_calendars(db: Session, m: Meeting, owner_id=None) -> None:
    """Apaga já os eventos de uma reunião eliminada (ou que mudou de responsável) do calendário do responsável.

    Melhor esforço: se a plataforma falhar, a reunião segue o seu caminho no CRM.
    """
    refs = dict(m.external_refs or {})
    if not refs:
        return
    owner_id = owner_id or m.owner_id
    for provider, ev_id in refs.items():
        conn = db.scalar(select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == m.tenant_id, IntegrationConnection.purpose == "calendar",
            IntegrationConnection.provider == provider, IntegrationConnection.user_id == owner_id))
        if not conn or provider not in PUSH:
            continue
        try:
            token = access_token(db, conn)
            url = f"{GCAL}/{ev_id}" if provider == "google" else f"{GRAPH}/{ev_id}"
            request("DELETE", url, headers={"Authorization": f"Bearer {token}"},
                    **({"params": {"sendUpdates": "none"}} if provider == "google" else {}))
        except PlatformError:
            pass
    m.external_refs = {}
    m.calendar_synced_at = None
