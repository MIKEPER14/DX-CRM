"""Ferramentas de consulta do assistente de IA.

O modelo de linguagem NUNCA escreve SQL nem acede à base de dados. Só pode pedir uma destas ferramentas, com
argumentos validados (Pydantic, campos extra proibidos). Cada ferramenta corre com o contexto do utilizador:
RLS da sessão, empresa ativa, permissões por funil e restrição dos comerciais às suas oportunidades — exatamente
os mesmos filtros do dashboard. Os resultados são limitados em número de linhas e devolvidos em JSON.
"""
from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select

from ..deps import Ctx
from ..models import (
    BusinessReview,
    Contact,
    IntegrationAsset,
    Lead,
    LeadStatus,
    Opportunity,
    OppStatus,
    SearchConsoleDaily,
    Stage,
    Task,
    Tenant,
)
from . import metrics as m

MAX_ROWS = 25
Periodo = Literal["hoje", "ontem", "7d", "30d", "mes_atual", "mes_anterior", "trimestre", "ano"]
PERIOD_LABEL = {"hoje": "hoje", "ontem": "ontem", "7d": "últimos 7 dias", "30d": "últimos 30 dias",
                "mes_atual": "mês atual", "mes_anterior": "mês anterior", "trimestre": "trimestre atual",
                "ano": "ano atual"}


class ToolError(ValueError):
    pass


def today() -> date:
    from ..routers.dashboard import _tz

    return datetime.now(_tz()).date()


def period_bounds(p: str) -> tuple[date, date]:
    t = today()
    if p == "hoje":
        return t, t
    if p == "ontem":
        return t - timedelta(days=1), t - timedelta(days=1)
    if p == "7d":
        return t - timedelta(days=6), t
    if p == "mes_atual":
        return t.replace(day=1), t
    if p == "mes_anterior":
        last = t.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    if p == "trimestre":
        return date(t.year, 3 * ((t.month - 1) // 3) + 1, 1), t
    if p == "ano":
        return date(t.year, 1, 1), t
    return t - timedelta(days=29), t


def _period(p: str) -> dict:
    a, b = period_bounds(p)
    return {"periodo": PERIOD_LABEL.get(p, p), "de": a.strftime("%d/%m/%Y"), "ate": b.strftime("%d/%m/%Y")}


def _filters(ctx: Ctx):
    from ..routers.dashboard import Filters

    return Filters(ctx, None, None, None, None, None)


def _owners(ctx: Ctx) -> dict:
    from ..routers.opportunities import owners_map

    return owners_map(ctx)


def _tenant_names(ctx: Ctx) -> dict:
    return {t.id: t.name for t in ctx.db.scalars(select(Tenant)).all()} if not ctx.active_tenant_id else {}


def _d(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        from ..routers.dashboard import _tz

        return v.astimezone(_tz()).strftime("%d/%m/%Y")
    return v.strftime("%d/%m/%Y")


def result(title: str, *, summary: dict | None = None, rows: list[dict] | None = None,
           columns: list[tuple[str, str, str]] | None = None, note: str | None = None, total: int | None = None) -> dict:
    rows = rows or []
    return {"title": title, "summary": summary or {}, "rows": rows[:MAX_ROWS],
            "columns": [{"key": k, "label": lab, "format": f} for k, lab, f in (columns or [])],
            "total_rows": total if total is not None else len(rows), "note": note, "empty": not rows and not summary}


# ---------------------------------------------------------------- Argumentos


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PeriodArgs(_Args):
    periodo: Periodo = Field("30d", description="Período de análise")


class SummaryArgs(PeriodArgs):
    comparar: Literal["anterior", "homologo", "nenhum"] = Field("anterior", description="Comparação")


class CampaignArgs(PeriodArgs):
    ordenar_por: Literal["roas", "receita", "investimento", "cpl", "vendas"] = "roas"


class LimitArgs(_Args):
    limite: int = Field(10, ge=1, le=MAX_ROWS)


class ForecastArgs(_Args):
    mes: Literal["atual", "proximo"] = "atual"


class ReviewArgs(PeriodArgs):
    max_estrelas: int = Field(2, ge=1, le=3, description="Avaliações com esta classificação ou inferior")


class SearchArgs(_Args):
    texto: str = Field(min_length=2, max_length=100, description="Nome, email, telefone ou empresa")


class KnowledgeArgs(_Args):
    pergunta: str = Field(min_length=2, max_length=500)


# ---------------------------------------------------------------- Ferramentas


def t_resumo(ctx: Ctx, a: SummaryArgs) -> dict:
    from ..routers.dashboard import build_summary

    d_from, d_to = period_bounds(a.periodo)
    comp = {"anterior": "previous", "homologo": "yoy", "nenhum": "none"}[a.comparar]
    s = build_summary(ctx, d_from, d_to, comp, _filters(ctx))
    k = s["kpis"]
    keys = {"new_leads": "Novas leads", "to_contact_leads": "Leads por contactar", "contacted_leads": "Leads contactadas",
            "qualified_leads": "Leads qualificadas", "lost_leads": "Leads perdidas", "meetings": "Reuniões agendadas",
            "proposals": "Propostas enviadas", "won_deals": "Negócios ganhos", "lost_deals": "Negócios perdidos",
            "conversion_rate": "Taxa de conversão (%)", "avg_response_hours": "Tempo médio de resposta (h)",
            "avg_deal_value": "Valor médio por negócio (€)", "revenue": "Receita comercial (€)",
            "pipeline_value": "Valor do pipeline (€)", "forecast": "Previsão ponderada (€)",
            "tasks_overdue": "Tarefas em atraso"}
    summary = {lab: k.get(key) for key, lab in keys.items()}
    if k.get("marketing"):
        mk = k["marketing"]
        summary.update({"Investimento (€)": mk["spend"], "Leads pagas (CRM)": mk["crm_paid_leads"],
                        "CPL (€)": mk["cpl"], "CPA (€)": mk["cpa"], "ROAS (receita CRM)": mk["roas"],
                        "CAC (€)": mk["cac"], "Conversões declaradas pelas plataformas": mk["platform_conversions"]})
    rows = []
    if "compare" in s:
        prev, delta = s["compare"]["kpis"], s["compare"]["delta_pct"]
        for key, lab in keys.items():
            if isinstance(k.get(key), (int, float)):
                rows.append({"indicador": lab, "atual": k.get(key), "anterior": prev.get(key),
                             "variacao": delta.get(key)})
    return result(f"Resumo comercial — {PERIOD_LABEL[a.periodo]}", summary={**_period(a.periodo), **summary},
                  rows=rows, columns=[("indicador", "Indicador", "text"), ("atual", "Atual", "number"),
                                      ("anterior", "Período anterior", "number"), ("variacao", "Variação", "pct")])


def t_campanhas(ctx: Ctx, a: CampaignArgs) -> dict:
    from ..routers.bi import profitability_rows

    d_from, d_to = period_bounds(a.periodo)
    rows = profitability_rows(ctx, _filters(ctx), d_from, d_to, "campaign")
    key = {"roas": "roas", "receita": "revenue", "investimento": "spend", "cpl": "cpl", "vendas": "won"}[a.ordenar_por]
    rev = key != "cpl"
    rows = [r for r in rows if r.get(key) is not None]
    rows.sort(key=lambda r: r[key], reverse=rev)
    out = [{"campanha": r["campaign"], "origem": r["source"], "investimento": r["spend"], "leads": r["leads"],
            "vendas": r["won"], "receita": r["revenue"], "cpl": r["cpl"], "roas": r["roas"]} for r in rows]
    return result(f"Rentabilidade por campanha — {PERIOD_LABEL[a.periodo]}", summary=_period(a.periodo), rows=out,
                  columns=[("campanha", "Campanha", "text"), ("origem", "Origem", "text"),
                           ("investimento", "Investimento", "eur"), ("leads", "Leads", "int"),
                           ("vendas", "Vendas", "int"), ("receita", "Receita", "eur"), ("cpl", "CPL", "eur"),
                           ("roas", "ROAS", "number")],
                  note="Receita e vendas registadas no CRM; investimento importado das plataformas.")


def t_por_contactar(ctx: Ctx, a: LimitArgs) -> dict:
    f = _filters(ctx)
    base = f.leads(select(Lead).where(Lead.status == LeadStatus.nova))
    total = ctx.db.scalar(select(func.count()).select_from(base.subquery())) or 0
    owners = _owners(ctx)
    rows = ctx.db.execute(base.add_columns(Contact).join(Contact, Contact.id == Lead.contact_id)
                          .order_by(Lead.received_at).limit(a.limite)).all()
    out = [{"contacto": c.full_name, "origem": lead.source, "campanha": lead.campaign, "recebida": _d(lead.received_at),
            "dias_em_espera": (today() - lead.received_at.date()).days,
            "responsavel": owners.get(lead.owner_id) if lead.owner_id else "Sem responsável"} for lead, c in rows]
    return result("Leads por contactar", summary={"Total por contactar": total}, rows=out, total=total,
                  columns=[("contacto", "Contacto", "text"), ("origem", "Origem", "text"),
                           ("campanha", "Campanha", "text"), ("recebida", "Recebida", "text"),
                           ("dias_em_espera", "Dias em espera", "int"), ("responsavel", "Responsável", "text")])


def t_comerciais(ctx: Ctx, a: PeriodArgs) -> dict:
    from ..routers.dashboard import _bounds

    start, end = _bounds(*period_bounds(a.periodo))
    f = _filters(ctx)
    closed = (Opportunity.closed_at >= start, Opportunity.closed_at < end)
    rows = ctx.db.execute(f.opps(select(
        Opportunity.owner_id,
        func.count().filter(Opportunity.status == OppStatus.won, *closed),
        func.count().filter(Opportunity.status == OppStatus.lost, *closed),
        func.coalesce(func.sum(Opportunity.value).filter(Opportunity.status == OppStatus.won, *closed), 0),
        func.count().filter(Opportunity.status == OppStatus.open),
    )).group_by(Opportunity.owner_id)).all()
    owners = _owners(ctx)
    out = [{"comercial": owners.get(o, "Sem responsável") if o else "Sem responsável", "ganhos": w, "perdidos": lo,
            "taxa_conversao": m.conversion_rate(w, w + lo), "receita": float(r), "em_aberto": op}
           for o, w, lo, r, op in rows]
    out.sort(key=lambda x: (-(x["taxa_conversao"] or 0), -x["receita"]))
    return result(f"Desempenho por comercial — {PERIOD_LABEL[a.periodo]}", summary=_period(a.periodo), rows=out,
                  columns=[("comercial", "Comercial", "text"), ("ganhos", "Ganhos", "int"),
                           ("perdidos", "Perdidos", "int"), ("taxa_conversao", "Taxa de conversão", "pct"),
                           ("receita", "Receita", "eur"), ("em_aberto", "Em aberto", "int")],
                  note="Taxa de conversão = ganhos / (ganhos + perdidos) no período.")


def t_cpl(ctx: Ctx, a: PeriodArgs) -> dict:
    from ..routers.bi import profitability_rows

    d_from, d_to = period_bounds(a.periodo)
    span = (d_to - d_from).days + 1
    p_from, p_to = d_from - timedelta(days=span), d_from - timedelta(days=1)
    f = _filters(ctx)
    cur = {(r["source"], r["campaign"]): r for r in profitability_rows(ctx, f, d_from, d_to)}
    prev = {(r["source"], r["campaign"]): r for r in profitability_rows(ctx, f, p_from, p_to)}
    out = []
    for k, r in cur.items():
        p = prev.get(k)
        if r.get("cpl") is None or not p or p.get("cpl") is None:
            continue
        out.append({"campanha": k[1], "origem": k[0], "cpl_atual": r["cpl"], "cpl_anterior": p["cpl"],
                    "variacao": m.delta_pct(r["cpl"], p["cpl"]), "leads": r["leads"], "investimento": r["spend"]})
    out.sort(key=lambda x: -(x["variacao"] or 0))
    up = [x for x in out if (x["variacao"] or 0) > 0]
    return result(f"Variação do custo por lead — {PERIOD_LABEL[a.periodo]} vs período anterior",
                  summary={**_period(a.periodo), "Campanhas com CPL a subir": len(up),
                           "Período de comparação": f"{p_from.strftime('%d/%m/%Y')} a {p_to.strftime('%d/%m/%Y')}"},
                  rows=out, columns=[("campanha", "Campanha", "text"), ("origem", "Origem", "text"),
                                     ("cpl_atual", "CPL atual", "eur"), ("cpl_anterior", "CPL anterior", "eur"),
                                     ("variacao", "Variação", "pct"), ("leads", "Leads", "int"),
                                     ("investimento", "Investimento", "eur")],
                  note="Só campanhas com investimento e leads nos dois períodos.")


def risk_rows(ctx: Ctx, limit: int = MAX_ROWS) -> tuple[list[dict], int]:
    """Oportunidades abertas em risco: tempo máximo na fase excedido, sem interação há 14+ dias ou próxima
    ação atrasada. Usado também pelos insights."""
    from ..routers.dashboard import _tz

    now = datetime.now(_tz())
    f = _filters(ctx)
    q = f.opps(select(Opportunity, Stage, Contact).join(Stage, Stage.id == Opportunity.stage_id)
               .join(Contact, Contact.id == Opportunity.contact_id).where(Opportunity.status == OppStatus.open))
    owners = _owners(ctx)
    out = []
    for o, st, c in ctx.db.execute(q.order_by(Opportunity.value.desc()).limit(2000)).all():
        reasons = []
        days_in = (now - o.stage_entered_at).days if o.stage_entered_at else 0
        if st.max_days and days_in > st.max_days:
            reasons.append(f"{days_in} dias na fase «{st.name}» (máx. {st.max_days})")
        last = o.last_interaction_at or o.created_at
        if last and (now - last).days >= 14:
            reasons.append(f"sem interação há {(now - last).days} dias")
        if o.next_action_at and o.next_action_at < now:
            reasons.append("próxima ação atrasada")
        if o.expected_close_date and o.expected_close_date < now.date():
            reasons.append("data prevista de fecho ultrapassada")
        if reasons:
            out.append({"oportunidade": o.title, "contacto": c.full_name, "fase": st.name, "valor": float(o.value or 0),
                        "responsavel": owners.get(o.owner_id) if o.owner_id else "Sem responsável",
                        "motivos": "; ".join(reasons), "id": str(o.id), "contact_id": str(c.id)})
    return out[:limit], len(out)


def t_risco(ctx: Ctx, a: LimitArgs) -> dict:
    rows, total = risk_rows(ctx, a.limite)
    return result("Oportunidades em risco", summary={"Oportunidades em risco": total,
                                                     "Valor em risco (€)": round(sum(r["valor"] for r in rows), 2)},
                  rows=rows, total=total,
                  columns=[("oportunidade", "Oportunidade", "text"), ("contacto", "Contacto", "text"),
                           ("fase", "Fase", "text"), ("valor", "Valor", "eur"), ("responsavel", "Responsável", "text"),
                           ("motivos", "Motivos", "text")])


def t_previsao(ctx: Ctx, a: ForecastArgs) -> dict:
    from ..routers.dashboard import _bounds

    t = today()
    first = t.replace(day=1) if a.mes == "atual" else (t.replace(day=28) + timedelta(days=4)).replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    f = _filters(ctx)
    rows = ctx.db.execute(f.opps(
        select(Opportunity.title, Opportunity.value, Stage.probability, Opportunity.expected_close_date, Stage.name)
        .join(Stage, Stage.id == Opportunity.stage_id)
        .where(Opportunity.status == OppStatus.open, Opportunity.expected_close_date >= first,
               Opportunity.expected_close_date <= last)).order_by(Opportunity.value.desc())).all()
    weighted = sum(float(v or 0) * (p or 0) / 100 for _, v, p, _, _ in rows)
    start, end = _bounds(first, last)
    won = ctx.db.execute(f.opps(select(func.count(), func.coalesce(func.sum(Opportunity.value), 0)).where(
        Opportunity.status == OppStatus.won, Opportunity.closed_at >= start, Opportunity.closed_at < end))).one()
    no_date = ctx.db.scalar(select(func.count()).select_from(f.opps(select(Opportunity).where(
        Opportunity.status == OppStatus.open, Opportunity.expected_close_date.is_(None))).subquery())) or 0
    out = [{"oportunidade": ti, "fase": sn, "valor": float(v or 0), "probabilidade": p,
            "ponderado": round(float(v or 0) * (p or 0) / 100, 2), "fecho_previsto": _d(dt)} for ti, v, p, dt, sn in rows]
    mes = first.strftime("%m/%Y")
    return result(f"Previsão de vendas — {mes}", summary={
        "Mês": mes, "Já ganho no mês (€)": float(won[1]), "Negócios ganhos no mês": won[0],
        "Pipeline com fecho previsto no mês (€)": round(sum(r["valor"] for r in out), 2),
        "Previsão ponderada do pipeline (€)": round(weighted, 2),
        "Previsão total (ganho + ponderado) (€)": round(float(won[1]) + weighted, 2),
        "Oportunidades abertas sem data prevista": no_date}, rows=out,
        columns=[("oportunidade", "Oportunidade", "text"), ("fase", "Fase", "text"), ("valor", "Valor", "eur"),
                 ("probabilidade", "Probabilidade %", "int"), ("ponderado", "Ponderado", "eur"),
                 ("fecho_previsto", "Fecho previsto", "text")],
        note="Valor ponderado = valor × probabilidade da fase. Oportunidades sem data prevista não entram.")


def t_avaliacoes(ctx: Ctx, a: ReviewArgs) -> dict:
    from ..routers.dashboard import _bounds

    start, end = _bounds(*period_bounds(a.periodo))
    names = _tenant_names(ctx)
    q = (select(BusinessReview, IntegrationAsset.name).join(IntegrationAsset, IntegrationAsset.id == BusinessReview.asset_id)
         .where(BusinessReview.rating >= 1, BusinessReview.rating <= a.max_estrelas,
                BusinessReview.created_at_ext >= start, BusinessReview.created_at_ext < end))
    if ctx.active_tenant_id:
        q = q.where(BusinessReview.tenant_id == ctx.active_tenant_id)
    rows = ctx.db.execute(q.order_by(BusinessReview.created_at_ext.desc()).limit(200)).all()
    out = [{**({"cliente": names.get(r.tenant_id)} if names else {}), "localizacao": loc, "estrelas": r.rating,
            "autor": r.reviewer, "comentario": (r.comment or "")[:300], "data": _d(r.created_at_ext),
            "respondida": bool(r.reply)} for r, loc in rows]
    cols = ([("cliente", "Cliente", "text")] if names else []) + [
        ("localizacao", "Localização", "text"), ("estrelas", "Estrelas", "int"), ("autor", "Autor", "text"),
        ("comentario", "Comentário", "text"), ("data", "Data", "text"), ("respondida", "Respondida", "bool")]
    return result(f"Avaliações Google com {a.max_estrelas} estrela(s) ou menos — {PERIOD_LABEL[a.periodo]}",
                  summary={**_period(a.periodo), "Avaliações negativas": len(out),
                           "Sem resposta": sum(1 for x in out if not x["respondida"])}, rows=out, columns=cols)


def t_organico(ctx: Ctx, a: PeriodArgs) -> dict:
    d_from, d_to = period_bounds(a.periodo)
    q = select(SearchConsoleDaily.query, func.sum(SearchConsoleDaily.clicks), func.sum(SearchConsoleDaily.impressions),
               func.sum(SearchConsoleDaily.position * SearchConsoleDaily.impressions)).where(
        SearchConsoleDaily.query != "", SearchConsoleDaily.day >= d_from, SearchConsoleDaily.day <= d_to)
    if ctx.active_tenant_id:
        q = q.where(SearchConsoleDaily.tenant_id == ctx.active_tenant_id)
    rows = ctx.db.execute(q.group_by(SearchConsoleDaily.query)
                          .order_by(func.sum(SearchConsoleDaily.impressions).desc()).limit(200)).all()
    out = [{"consulta": qq, "cliques": int(c or 0), "impressoes": int(i or 0), "ctr": m.ctr(c, i),
            "posicao": round(float(pw or 0) / i, 1) if i else None} for qq, c, i, pw in rows]
    return result(f"Pesquisa orgânica (Search Console) — {PERIOD_LABEL[a.periodo]}",
                  summary={**_period(a.periodo), "Cliques": sum(x["cliques"] for x in out),
                           "Impressões": sum(x["impressoes"] for x in out)} if out else {}, rows=out,
                  columns=[("consulta", "Consulta", "text"), ("cliques", "Cliques", "int"),
                           ("impressoes", "Impressões", "int"), ("ctr", "CTR", "pct"), ("posicao", "Posição", "number")],
                  note=None if out else "Sem dados do Search Console para este período.")


def t_tarefas(ctx: Ctx, a: LimitArgs) -> dict:
    from ..routers.dashboard import _tz

    f = _filters(ctx)
    base = f.tasks(select(Task).where(Task.status == "pendente", Task.due_at < datetime.now(_tz())))
    total = ctx.db.scalar(select(func.count()).select_from(base.subquery())) or 0
    owners = _owners(ctx)
    rows = ctx.db.scalars(base.order_by(Task.due_at).limit(a.limite)).all()
    out = [{"tarefa": t.title, "prazo": _d(t.due_at), "prioridade": t.priority,
            "responsavel": owners.get(t.owner_id) if t.owner_id else "Sem responsável"} for t in rows]
    return result("Tarefas em atraso", summary={"Tarefas em atraso": total}, rows=out, total=total,
                  columns=[("tarefa", "Tarefa", "text"), ("prazo", "Prazo", "text"),
                           ("prioridade", "Prioridade", "text"), ("responsavel", "Responsável", "text")])


def t_contacto(ctx: Ctx, a: SearchArgs) -> dict:
    term = f"%{a.texto.strip()}%"
    q = select(Contact).where(or_(
        func.concat(Contact.first_name, " ", Contact.last_name).ilike(term), Contact.email.ilike(term),
        Contact.phone.ilike(term), Contact.company_name.ilike(term)))
    if ctx.active_tenant_id:
        q = q.where(Contact.tenant_id == ctx.active_tenant_id)
    contacts = ctx.db.scalars(q.order_by(Contact.updated_at.desc()).limit(10)).all()
    f = _filters(ctx)
    out = []
    for c in contacts:
        opps = ctx.db.execute(f.opps(select(Opportunity, Stage).join(Stage, Stage.id == Opportunity.stage_id)
                                     .where(Opportunity.contact_id == c.id)).limit(5)).all()
        out.append({"contacto": c.full_name, "empresa": c.company_name, "email": c.email, "origem": c.first_source,
                    "oportunidades": "; ".join(f"{o.title} ({st.name}, {float(o.value or 0):.0f} €)" for o, st in opps)
                    or "—", "lead_score": max((o.lead_score or 0 for o, _ in opps), default=None),
                    "contact_id": str(c.id)})
    return result(f"Contactos encontrados para «{a.texto}»", rows=out,
                  columns=[("contacto", "Contacto", "text"), ("empresa", "Empresa", "text"),
                           ("email", "Email", "text"), ("origem", "Origem", "text"),
                           ("oportunidades", "Oportunidades", "text"), ("lead_score", "Lead Scoring", "int")])


def t_conhecimento(ctx: Ctx, a: KnowledgeArgs) -> dict:
    from . import knowledge

    if not ctx.active_tenant_id:
        raise ToolError("Selecione uma empresa para pesquisar a base de conhecimento.")
    hits = knowledge.search(ctx.db, ctx.active_tenant_id, a.pergunta, 5)
    return result("Base de conhecimento", rows=[{"documento": h["title"], "excerto": h["text"][:1200],
                                                 "relevancia": h["score"]} for h in hits],
                  columns=[("documento", "Documento", "text"), ("excerto", "Excerto", "text"),
                           ("relevancia", "Relevância", "number")],
                  note=None if hits else "Nada encontrado na base de conhecimento.")


@dataclass
class Tool:
    name: str
    description: str
    args: type[_Args]
    fn: Callable[[Ctx, _Args], dict]
    label: str
    example: str | None = None


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("resumo_comercial", "Indicadores comerciais e de marketing do período (leads, reuniões, propostas, negócios "
         "ganhos/perdidos, taxa de conversão, receita, pipeline, previsão, investimento, CPL, CPA, ROAS, CAC), com "
         "comparação com o período anterior ou homólogo.", SummaryArgs, t_resumo, "Resumo comercial",
         "Faz um resumo comercial deste mês"),
    Tool("rentabilidade_campanhas", "Rentabilidade por campanha: investimento, leads, vendas e receita registadas no "
         "CRM, CPL e ROAS. Usar para 'campanha mais rentável'.", CampaignArgs, t_campanhas, "Rentabilidade por campanha",
         "Qual foi a campanha mais rentável este mês?"),
    Tool("leads_por_contactar", "Número de leads ainda não contactadas e as mais antigas.", LimitArgs, t_por_contactar,
         "Leads por contactar", "Quantas leads ainda não foram contactadas?"),
    Tool("desempenho_comerciais", "Negócios ganhos, perdidos, taxa de conversão e receita por comercial.", PeriodArgs,
         t_comerciais, "Desempenho por comercial", "Qual é o comercial com maior taxa de conversão?"),
    Tool("variacao_custo_por_lead", "Campanhas cujo custo por lead (CPL) subiu ou desceu face ao período anterior.",
         PeriodArgs, t_cpl, "Variação do CPL", "Que campanhas aumentaram o custo por lead?"),
    Tool("oportunidades_em_risco", "Oportunidades abertas em risco (tempo na fase excedido, sem interação, ações "
         "atrasadas).", LimitArgs, t_risco, "Oportunidades em risco", "Que oportunidades estão em risco?"),
    Tool("previsao_vendas", "Previsão de vendas do mês: já ganho mais pipeline ponderado com fecho previsto.",
         ForecastArgs, t_previsao, "Previsão de vendas", "Qual é a previsão de vendas deste mês?"),
    Tool("avaliacoes_negativas", "Avaliações negativas do Google Business Profile, por cliente e localização.",
         ReviewArgs, t_avaliacoes, "Avaliações negativas", "Que clientes receberam avaliações negativas?"),
    Tool("pesquisa_organica", "Consultas de pesquisa orgânica do Search Console: cliques, impressões, CTR e posição.",
         PeriodArgs, t_organico, "Pesquisa orgânica", "Quais as pesquisas orgânicas com mais impressões?"),
    Tool("tarefas_em_atraso", "Tarefas pendentes com prazo ultrapassado.", LimitArgs, t_tarefas, "Tarefas em atraso",
         "Que tarefas estão em atraso?"),
    Tool("procurar_contacto", "Procura contactos por nome, email, telefone ou empresa e mostra as suas oportunidades.",
         SearchArgs, t_contacto, "Procurar contacto"),
    Tool("pesquisar_base_conhecimento", "Pesquisa nos documentos da base de conhecimento da empresa (serviços, preços, "
         "processos, respostas frequentes).", KnowledgeArgs, t_conhecimento, "Base de conhecimento"),
]}

# Pergunta de custo por cliente: o CAC está no resumo comercial.
QUICK_QUESTIONS = [t.example for t in TOOLS.values() if t.example] + ["Qual foi o custo por cliente adquirido?"]


def schemas() -> list[dict]:
    """Definições das ferramentas no formato de function calling (Ollama/OpenAI)."""
    out = []
    for t in TOOLS.values():
        sch = t.args.model_json_schema()
        sch.pop("title", None)
        for p in (sch.get("properties") or {}).values():
            p.pop("title", None)
        sch.setdefault("properties", {})
        sch["additionalProperties"] = False
        out.append({"type": "function", "function": {"name": t.name, "description": t.description,
                                                     "parameters": sch}})
    return out


def run(ctx: Ctx, name: str, args: dict | None) -> dict:
    """Valida e executa uma ferramenta. Lança ToolError com mensagem legível."""
    tool = TOOLS.get(name)
    if not tool:
        raise ToolError(f"Ferramenta desconhecida: {name}")
    try:
        parsed = tool.args.model_validate(args or {})
    except ValidationError as e:
        first = e.errors()[0]
        raise ToolError(f"Argumentos inválidos para {name}: {'.'.join(map(str, first['loc']))} — {first['msg']}") from e
    return tool.fn(ctx, parsed)

