"""Fórmulas de indicadores. Todas protegidas contra divisão por zero (devolvem None)."""
from decimal import Decimal

Number = int | float | Decimal | None


def safe_div(a: Number, b: Number) -> float | None:
    if a is None or b in (None, 0):
        return None
    return float(a) / float(b)


def cpl(spend: Number, leads: Number) -> float | None:
    """CPL = Investimento / Leads atribuídas"""
    return safe_div(spend, leads)


def cpa(spend: Number, acquisitions: Number) -> float | None:
    """CPA = Investimento / Aquisições atribuídas"""
    return safe_div(spend, acquisitions)


def roas(revenue: Number, spend: Number) -> float | None:
    """ROAS = Receita atribuída / Investimento publicitário"""
    return safe_div(revenue, spend)


def conversion_rate(won: Number, eligible: Number) -> float | None:
    """Taxa de conversão = Negócios ganhos / Oportunidades elegíveis x 100"""
    r = safe_div(won, eligible)
    return None if r is None else r * 100


def weighted_value(value: Number, probability_pct: Number) -> float:
    """Valor ponderado = Valor da oportunidade x Probabilidade de venda"""
    return float(value or 0) * float(probability_pct or 0) / 100


def cac(acquisition_costs: Number, new_customers: Number) -> float | None:
    """CAC = Custos de aquisição / Novos clientes adquiridos"""
    return safe_div(acquisition_costs, new_customers)


def ctr(clicks: Number, impressions: Number) -> float | None:
    r = safe_div(clicks, impressions)
    return None if r is None else r * 100


def cpc(spend: Number, clicks: Number) -> float | None:
    return safe_div(spend, clicks)


def cpm(spend: Number, impressions: Number) -> float | None:
    r = safe_div(spend, impressions)
    return None if r is None else r * 1000


def delta_pct(current: Number, previous: Number) -> float | None:
    if current is None or previous in (None, 0):
        return None
    return (float(current) - float(previous)) / abs(float(previous)) * 100
