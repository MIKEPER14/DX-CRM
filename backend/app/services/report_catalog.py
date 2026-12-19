"""Catálogo de indicadores, gráficos e tabelas disponíveis no construtor de relatórios e nos objetivos.

Os rótulos e formatos são partilhados pelo frontend (GET /reports/catalog) e pelas exportações PDF/Excel/CSV.
"""
from datetime import date, timedelta

# fmt: int | eur | pct | hours | ratio | num
KPIS: dict[str, tuple[str, str, str]] = {
    # chave: (rótulo, formato, grupo)
    "total_leads": ("Total de leads", "int", "Comercial"),
    "new_leads": ("Novas leads", "int", "Comercial"),
    "contacted_leads": ("Leads contactadas", "int", "Comercial"),
    "to_contact_leads": ("Leads por contactar", "int", "Comercial"),
    "qualified_leads": ("Leads qualificadas", "int", "Comercial"),
    "lost_leads": ("Leads perdidas", "int", "Comercial"),
    "meetings": ("Reuniões agendadas", "int", "Comercial"),
    "meetings_held": ("Reuniões realizadas", "int", "Comercial"),
    "proposals": ("Propostas enviadas", "int", "Comercial"),
    "won_deals": ("Negócios ganhos", "int", "Comercial"),
    "lost_deals": ("Negócios perdidos", "int", "Comercial"),
    "conversion_rate": ("Taxa de conversão", "pct", "Comercial"),
    "avg_response_hours": ("Tempo médio de resposta", "hours", "Comercial"),
    "avg_deal_value": ("Valor médio por negócio", "eur", "Comercial"),
    "revenue": ("Receita comercial", "eur", "Comercial"),
    "pipeline_value": ("Valor do pipeline (atual)", "eur", "Comercial"),
    "forecast": ("Previsão de vendas (atual)", "eur", "Comercial"),
    "tasks_overdue": ("Tarefas em atraso (atual)", "int", "Comercial"),
    "marketing.spend": ("Investimento", "eur", "Marketing"),
    "marketing.impressions": ("Impressões", "int", "Marketing"),
    "marketing.clicks": ("Cliques", "int", "Marketing"),
    "marketing.ctr": ("CTR", "pct", "Marketing"),
    "marketing.cpc": ("CPC", "eur", "Marketing"),
    "marketing.cpm": ("CPM", "eur", "Marketing"),
    "marketing.platform_conversions": ("Conversões (declaradas pelas plataformas)", "num", "Marketing"),
    "marketing.platform_roas": ("ROAS (declarado pelas plataformas)", "ratio", "Marketing"),
    "marketing.crm_paid_leads": ("Leads de campanhas pagas (CRM)", "int", "Marketing"),
    "marketing.cpl": ("Custo por lead (CPL)", "eur", "Marketing"),
    "marketing.crm_paid_won": ("Aquisições de campanhas pagas (CRM)", "int", "Marketing"),
    "marketing.cpa": ("Custo por aquisição (CPA)", "eur", "Marketing"),
    "marketing.attributed_revenue": ("Receita atribuída (CRM)", "eur", "Marketing"),
    "marketing.roas": ("ROAS (receita registada no CRM)", "ratio", "Marketing"),
    "marketing.cac": ("CAC", "eur", "Marketing"),
}

CHARTS: dict[str, str] = {
    "leads_daily": "Evolução diária de leads",
    "sales_monthly": "Evolução mensal de vendas",
    "spend_vs_revenue": "Investimento versus receita",
    "leads_by_source": "Leads por origem",
    "leads_by_campaign": "Leads por campanha",
    "leads_by_channel": "Leads por canal",
    "funnel": "Funil de conversão (atual)",
    "by_owner": "Performance por comercial",
    "opps_distribution": "Distribuição de oportunidades em aberto",
    "platform_comparison": "Comparação entre plataformas",
}

TABLES: dict[str, str] = {
    "won_deals": "Negócios ganhos no período",
    "by_owner": "Performance por comercial",
    "profitability": "Rentabilidade por campanha",
    "goals": "Objetivos do período",
}

# Métricas que podem ter objetivos (calculadas a partir dos registos do CRM).
GOAL_METRICS: dict[str, str] = {
    "new_leads": "Novas leads",
    "qualified_leads": "Leads qualificadas",
    "meetings": "Reuniões agendadas",
    "won_deals": "Negócios ganhos",
    "revenue": "Receita comercial",
}

PERIODS = ("today", "yesterday", "7d", "30d", "month", "prev_month", "quarter", "year", "custom")


def kpi_value(kpis: dict, key: str):
    if key.startswith("marketing."):
        mk = kpis.get("marketing")
        return mk.get(key.split(".", 1)[1]) if mk else None
    return kpis.get(key)


def resolve_period(period: dict, today: date) -> tuple[date, date]:
    """Mesmas regras de periods.ts no frontend (datas inclusivas, calendário de Lisboa)."""
    preset = (period or {}).get("preset") or "30d"
    if preset == "today":
        return today, today
    if preset == "yesterday":
        d = today - timedelta(days=1)
        return d, d
    if preset == "7d":
        return today - timedelta(days=6), today
    if preset == "month":
        return today.replace(day=1), today
    if preset == "prev_month":
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    if preset == "quarter":
        return date(today.year, (today.month - 1) // 3 * 3 + 1, 1), today
    if preset == "year":
        return date(today.year, 1, 1), today
    if preset == "custom":
        try:
            d_from, d_to = date.fromisoformat(period["from"]), date.fromisoformat(period["to"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Período personalizado inválido.") from None
        return d_from, d_to
    return today - timedelta(days=29), today


def period_end(period_type: str, start: date) -> date:
    if period_type == "month":
        nxt = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    elif period_type == "quarter":
        m = start.month + 3
        nxt = date(start.year + (m - 1) // 12, (m - 1) % 12 + 1, 1)
    else:
        nxt = date(start.year + 1, 1, 1)
    return nxt - timedelta(days=1)


def fmt_value(v, fmt: str) -> str:
    """Formato português para exportações (1 234,56 €; 12,3 %)."""
    if v is None:
        return "—"

    def num(x: float, dec: int) -> str:
        s = f"{x:,.{dec}f}"
        return s.replace(",", " ").replace(".", ",")

    if fmt == "int":
        return num(float(v), 0)
    if fmt == "eur":
        return num(float(v), 2) + " €"
    if fmt == "pct":
        return num(float(v), 1) + " %"
    if fmt == "hours":
        return num(float(v), 1) + " h"
    if fmt == "ratio":
        return num(float(v), 2) + "x"
    return num(float(v), 2)
