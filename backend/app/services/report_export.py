"""Exportação de relatórios para PDF (reportlab), Excel (openpyxl) e CSV.

Recebe o resultado de `run_report` (já calculado e autorizado) e só trata da apresentação.
"""
import base64
import csv
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from . import report_catalog as cat
from .tabular import _safe

ORANGE = colors.HexColor("#FF6600")
BLACK = colors.HexColor("#151515")
DARK = colors.HexColor("#303030")
LIGHT = colors.HexColor("#F5F6F8")
SERIES = [ORANGE, DARK, colors.HexColor("#9A9A9A"), colors.HexColor("#FFB27F"), colors.HexColor("#5C5C5C")]

SOURCE_LABELS = {
    "google_ads": "Google Ads", "meta_ads": "Meta Ads", "linkedin_ads": "LinkedIn Ads",
    "meta_organico": "Meta (orgânico)", "linkedin_organico": "LinkedIn (orgânico)", "organico": "Pesquisa orgânica",
    "direto": "Direto", "referencia": "Referência", "email": "Email", "manual": "Manual",
    "desconhecida": "Desconhecida", "website": "Formulário website", "whatsapp": "WhatsApp",
    "chat": "Chat / Agente", "telefone": "Telefone",
}


def _d(s: str | None) -> str:
    if not s:
        return "—"
    try:
        return date.fromisoformat(s[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return s


def _src(v) -> str:
    return SOURCE_LABELS.get(v, v) if v else "Sem informação"


# ---------------------------------------------------------------- Estrutura comum (linhas tabulares)


def kpi_rows(tenant: dict, keys: list[str]) -> list[list]:
    cmp_k = (tenant.get("compare") or {}).get("kpis") or {}
    rows = []
    for k in keys:
        label, fmt, _ = cat.KPIS[k]
        cur = cat.kpi_value(tenant["kpis"], k)
        prev = cat.kpi_value(cmp_k, k) if cmp_k else None
        delta = None
        if tenant.get("compare") and isinstance(cur, int | float) and isinstance(prev, int | float) and prev:
            delta = (cur - prev) / abs(prev) * 100
        rows.append([label, cur, prev, delta, fmt])
    return rows


def chart_table(key: str, data) -> tuple[list[str], list[list]]:
    data = data or []
    if key == "leads_daily":
        return ["Data", "Leads"], [[_d(r["date"]), r["leads"]] for r in data]
    if key == "sales_monthly":
        return ["Mês", "Negócios", "Receita (€)"], [[r["month"], r["deals"], r["revenue"]] for r in data]
    if key == "spend_vs_revenue":
        return ["Data", "Investimento (€)", "Receita (€)"], [[_d(r["date"]), r["spend"], r["revenue"]] for r in data]
    if key in ("leads_by_source", "leads_by_channel"):
        return ["Nome", "Leads"], [[_src(r["name"]), r["value"]] for r in data]
    if key == "leads_by_campaign":
        return ["Campanha", "Leads"], [[r["name"], r["value"]] for r in data]
    if key == "funnel":
        return ["Fase", "Oportunidades", "Valor (€)"], [[r["stage"], r["count"], r["value"]] for r in data]
    if key == "by_owner":
        return ["Comercial", "Ganhos", "Perdidos", "Receita (€)", "Em aberto", "Conversão (%)"], [
            [r["owner"], r["won"], r["lost"], r["revenue"], r["open"], r["conversion_rate"]] for r in data]
    if key == "opps_distribution":
        return ["Origem", "Oportunidades", "Valor (€)"], [[_src(r["name"]), r["count"], r["value"]] for r in data]
    if key == "platform_comparison":
        return ["Plataforma", "Investimento (€)", "Impressões", "Cliques", "Conversões (plataforma)", "CTR (%)",
                "CPC (€)"], [[_src(r["platform"]), r["spend"], r["impressions"], r["clicks"], r["conversions"],
                             r["ctr"], r["cpc"]] for r in data]
    return [], []


def table_rows(key: str, data) -> tuple[list[str], list[list]]:
    data = data or []
    if key == "won_deals":
        return ["Oportunidade", "Valor (€)", "Data de fecho", "Origem", "Campanha", "Responsável"], [
            [r["title"], r["value"], _d(r["closed_at"]), _src(r["source"]), r["campaign"] or "—", r["owner"] or "—"]
            for r in data]
    if key == "by_owner":
        return chart_table("by_owner", data)
    if key == "profitability":
        return ["Origem", "Campanha", "Investimento (€)", "Leads (CRM)", "Negócios ganhos", "Receita (€)", "CPL (€)",
                "CPA (€)", "ROAS"], [
            [_src(r["source"]), r["campaign"] or "—", r["spend"], r["leads"], r["won"], r["revenue"], r["cpl"],
             r["cpa"], r["roas"]] for r in data]
    if key == "goals":
        def gv(r, k):
            return r[k] if r["metric"] == "revenue" else int(round(r[k]))

        return ["Objetivo", "Período", "Responsável", "Meta", "Realizado", "Progresso (%)"], [
            [r["metric_label"], f'{_d(r["period_start"])} – {_d(r["period_end"])}', r["owner_name"] or "Empresa",
             gv(r, "target"), gv(r, "actual"), r["progress_pct"]] for r in data]
    return [], []


def _fmt_cell(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Sim" if v else "Não"
    if isinstance(v, int):
        return cat.fmt_value(v, "int")
    if isinstance(v, float):
        return cat.fmt_value(v, "num")
    return str(v)


def _block_title(b: dict) -> str:
    if b.get("title"):
        return b["title"]
    if b["type"] == "kpis":
        return "Indicadores"
    if b["type"] == "chart":
        return cat.CHARTS.get(b.get("chart"), "Gráfico")
    if b["type"] == "table":
        return cat.TABLES.get(b.get("table"), "Tabela")
    return "Comentário"


# ---------------------------------------------------------------- PDF


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=BLACK,
                                alignment=0, spaceAfter=2),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=9, textColor=DARK, leading=12),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=13, textColor=BLACK,
                             spaceBefore=10, spaceAfter=4),
        "h3": ParagraphStyle("h3", parent=ss["Heading3"], fontName="Helvetica-Bold", fontSize=10.5,
                             textColor=BLACK, spaceBefore=8, spaceAfter=4),
        "body": ParagraphStyle("b", parent=ss["Normal"], fontSize=9.5, leading=13, textColor=BLACK),
        "small": ParagraphStyle("sm", parent=ss["Normal"], fontSize=7.5, textColor=DARK),
        "demo": ParagraphStyle("d", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=8.5,
                               textColor=colors.white, backColor=ORANGE, borderPadding=(3, 4, 3, 4), spaceAfter=6),
        "right": ParagraphStyle("r", parent=ss["Normal"], fontSize=8, alignment=TA_RIGHT),
    }


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _table(headers: list[str], rows: list[list], widths=None, numeric_cols: set[int] | None = None) -> Table:
    if numeric_cols is None:
        numeric_cols = {i for i in range(len(headers))
                        if any(isinstance(r[i], int | float) and not isinstance(r[i], bool) for r in rows if i < len(r))}
    data = [headers] + [[_fmt_cell(c) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), BLACK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        *[("ALIGN", (i, 0), (i, -1), "RIGHT") for i in sorted(numeric_cols)],
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, 0), 1, ORANGE),
    ]
    t.setStyle(TableStyle(style))
    return t


def _axis_fmt(v) -> str:
    return f"{v:,.0f}".replace(",", " ") if abs(v) >= 1 or v == 0 else f"{v:.1f}".replace(".", ",")


def _chart_drawing(key: str, data, width: float) -> Drawing | None:
    data = data or []
    if not data:
        return None
    h = 170
    d = Drawing(width, h)
    if key in ("leads_daily", "spend_vs_revenue"):
        lc = HorizontalLineChart()
        lc.x, lc.y, lc.width, lc.height = 40, 30, width - 60, h - 55
        if key == "leads_daily":
            series = [[r["leads"] for r in data]]
            names = ["Leads"]
        else:
            series = [[r["spend"] for r in data], [r["revenue"] for r in data]]
            names = ["Investimento (€)", "Receita (€)"]
        lc.data = series
        step = max(1, len(data) // 8)
        lc.categoryAxis.categoryNames = [_d(r["date"])[:5] if i % step == 0 else "" for i, r in enumerate(data)]
        lc.categoryAxis.labels.fontSize = 6.5
        lc.categoryAxis.labels.fontName = "Helvetica"
        lc.valueAxis.labels.fontSize = 7
        lc.valueAxis.labels.fontName = "Helvetica"
        lc.valueAxis.valueMin = 0
        lc.valueAxis.labelTextFormat = _axis_fmt
        top = max((max(sr) for sr in series if sr), default=0)
        if top <= 10:
            lc.valueAxis.valueMax = max(top, 1)
            lc.valueAxis.valueStep = 1
        for i in range(len(series)):
            lc.lines[i].strokeColor = SERIES[i]
            lc.lines[i].strokeWidth = 1.6
        d.add(lc)
        if len(names) > 1:
            lg = Legend()
            lg.x, lg.y, lg.fontSize, lg.alignment = width - 200, h - 8, 7.5, "right"
            lg.fontName = "Helvetica"
            lg.columnMaximum, lg.deltax = 1, 90
            lg.colorNamePairs = [(SERIES[i], n) for i, n in enumerate(names)]
            d.add(lg)
        return d

    if key == "sales_monthly":
        labels, values = [r["month"][5:] + "/" + r["month"][2:4] for r in data], [r["revenue"] for r in data]
    elif key in ("leads_by_source", "leads_by_channel"):
        labels, values = [_src(r["name"]) for r in data], [r["value"] for r in data]
    elif key == "leads_by_campaign":
        labels, values = [str(r["name"])[:28] for r in data], [r["value"] for r in data]
    elif key == "funnel":
        labels, values = [r["stage"] for r in data], [r["count"] for r in data]
    elif key == "by_owner":
        labels, values = [r["owner"] for r in data], [r["revenue"] for r in data]
    elif key == "opps_distribution":
        labels, values = [_src(r["name"]) for r in data], [r["value"] for r in data]
    elif key == "platform_comparison":
        labels, values = [_src(r["platform"]) for r in data], [r["spend"] for r in data]
    else:
        return None

    if key in ("funnel", "leads_by_campaign", "by_owner"):
        h = max(90, 18 * len(labels) + 30)
        d = Drawing(width, h)
        bc = HorizontalBarChart()
        bc.x, bc.y, bc.width, bc.height = 120, 15, width - 150, h - 25
        bc.data = [list(reversed(values))]
        bc.categoryAxis.categoryNames = list(reversed(labels))
    else:
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 40, 30, width - 60, h - 50
        bc.data = [values]
        bc.categoryAxis.categoryNames = labels
        bc.categoryAxis.labels.angle = 30 if len(labels) > 6 else 0
        bc.categoryAxis.labels.boxAnchor = "ne" if len(labels) > 6 else "n"
    bc.categoryAxis.labels.fontSize = 7
    bc.categoryAxis.labels.fontName = "Helvetica"
    bc.valueAxis.labels.fontSize = 7
    bc.valueAxis.labels.fontName = "Helvetica"
    bc.valueAxis.valueMin = 0
    bc.valueAxis.labelTextFormat = _axis_fmt
    if values and max(values) <= 10:
        bc.valueAxis.valueMax = max(max(values), 1)
        bc.valueAxis.valueStep = 1
    bc.bars[0].fillColor = ORANGE
    bc.bars[0].strokeColor = None
    d.add(bc)
    return d


def _logo_flowable(logo: str | None):
    if not logo:
        return None
    try:
        raw = base64.b64decode(logo.split(",", 1)[1])
        ir = ImageReader(io.BytesIO(raw))
        w, h = ir.getSize()
        max_w, max_h = 45 * mm, 16 * mm
        scale = min(max_w / w, max_h / h, 1)
        return Image(io.BytesIO(raw), width=w * scale, height=h * scale)
    except Exception:  # noqa: BLE001
        return None


def to_pdf(report: dict, logo: str | None = None) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=report["name"], author="DX-CRM by Digital Xperience")
    width = A4[0] - 32 * mm

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setStrokeColor(ORANGE)
        canvas.setLineWidth(1)
        canvas.line(16 * mm, 11 * mm, A4[0] - 16 * mm, 11 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(DARK)
        canvas.drawString(16 * mm, 7 * mm, "DX-CRM by Digital Xperience")
        canvas.drawRightString(A4[0] - 16 * mm, 7 * mm, f"Página {_doc.page}")
        canvas.restoreState()

    story = []
    period = f'{_d(report["period"]["from"])} a {_d(report["period"]["to"])}'
    cmp_txt = (f' · comparação com {_d(report["compare"]["from"])} a {_d(report["compare"]["to"])}'
               if report.get("compare") else "")
    gen = report["generated_at"]
    gen_txt = f"{_d(gen[:10])} {gen[11:16]}"
    blocks = report["config"]["blocks"]

    for ti, tenant in enumerate(report["tenants"]):
        if ti:
            story.append(PageBreak())
        head = [Paragraph(_esc(report["name"]), st["title"]),
                Paragraph(f'<b>{_esc(tenant["tenant_name"])}</b> · {period}{cmp_txt}', st["sub"]),
                Paragraph(f"Gerado em {gen_txt} (Europe/Lisbon)", st["small"])]
        lg = _logo_flowable(logo)
        if lg:
            t = Table([[head, lg]], colWidths=[width - 50 * mm, 50 * mm])
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            story.append(t)
        else:
            story.extend(head)
        story.append(Spacer(1, 4))
        if tenant.get("is_demo"):
            story.append(Paragraph("DADOS DE DEMONSTRAÇÃO — valores fictícios, não representam resultados reais.",
                                   st["demo"]))
        line = Table([[""]], colWidths=[width], rowHeights=[2])
        line.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ORANGE)]))
        story += [line, Spacer(1, 6)]

        for b in blocks:
            title = Paragraph(_esc(_block_title(b)), st["h3"])
            if b["type"] == "kpis":
                rows = kpi_rows(tenant, b["keys"])
                has_cmp = bool(tenant.get("compare"))
                headers = ["Indicador", "Valor"] + (["Período anterior", "Variação"] if has_cmp else [])
                data = []
                for label, cur, prev, delta, fmt in rows:
                    r = [label, cat.fmt_value(cur, fmt)]
                    if has_cmp:
                        r += [cat.fmt_value(prev, fmt), "—" if delta is None else
                              ("+" if delta > 0 else "") + cat.fmt_value(delta, "pct")]
                    data.append(r)
                w = [width * 0.46, width * 0.18] + ([width * 0.18, width * 0.18] if has_cmp else [])
                story.append(KeepTogether([title, _table(headers, data, w, set(range(1, len(headers))))]))
            elif b["type"] == "chart":
                series = tenant["charts"].get(b["chart"])
                dr = _chart_drawing(b["chart"], series, width)
                if dr is None:
                    story.append(KeepTogether([title, Paragraph("Sem dados no período.", st["body"])]))
                else:
                    story.append(KeepTogether([title, dr]))
            elif b["type"] == "table":
                headers, rows = table_rows(b["table"], tenant["tables"].get(b["table"]))
                if not rows:
                    story.append(KeepTogether([title, Paragraph("Sem registos no período.", st["body"])]))
                else:
                    story += [title, _table(headers, rows)]
            else:
                paras = [Paragraph(_esc(p).replace("\n", "<br/>"), st["body"])
                         for p in (b.get("text") or "").split("\n\n")]
                story.append(KeepTogether([title, *paras]))
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            "Notas: as conversões e o ROAS \"declarados pelas plataformas\" vêm das plataformas de anúncios; as leads, "
            "negócios e receita vêm dos registos do CRM. Divisões por zero são apresentadas como \"—\".", st["small"]))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ---------------------------------------------------------------- Excel


def _sheet_name(base: str, used: set) -> str:
    name = "".join(c for c in base if c not in '[]:*?/\\')[:31] or "Folha"
    n, cand = 2, name
    while cand in used:
        suffix = f" ({n})"
        cand = name[: 31 - len(suffix)] + suffix
        n += 1
    used.add(cand)
    return cand


def _write_sheet(ws, headers: list[str], rows: list[list]) -> None:
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="151515")
    for r in rows:
        ws.append([_safe(v) for v in r])
    for i, h in enumerate(headers, start=1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:200] if i - 1 < len(r)]) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(max(width, 10), 50)
    ws.freeze_panes = "A2"


def to_xlsx(report: dict) -> bytes:
    wb = Workbook()
    used: set = set()
    ws = wb.active
    ws.title = _sheet_name("Resumo", used)
    demo = any(t.get("is_demo") for t in report["tenants"])
    info = [
        ["Relatório", report["name"]],
        ["Clientes", ", ".join(t["tenant_name"] for t in report["tenants"])],
        ["Período", f'{_d(report["period"]["from"])} a {_d(report["period"]["to"])}'],
        ["Comparação", f'{_d(report["compare"]["from"])} a {_d(report["compare"]["to"])}' if report.get("compare")
         else "Sem comparação"],
        ["Gerado em", report["generated_at"].replace("T", " ")],
    ]
    if demo:
        info.append(["Atenção", "DADOS DE DEMONSTRAÇÃO — valores fictícios"])
    for r in info:
        ws.append([_safe(v) for v in r])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 70

    blocks = report["config"]["blocks"]
    multi = len(report["tenants"]) > 1
    for b in blocks:
        title = _block_title(b)
        if b["type"] == "text":
            ws.append([])
            ws.append([_safe(title), _safe(b.get("text") or "")])
            ws.cell(ws.max_row, 1).font = Font(bold=True)
            continue
        headers: list[str] = []
        rows: list[list] = []
        for t in report["tenants"]:
            if b["type"] == "kpis":
                headers = ["Indicador", "Valor", "Período anterior", "Variação (%)"]
                rows += [([t["tenant_name"]] if multi else []) + [label, cur, prev, delta]
                         for label, cur, prev, delta, _ in kpi_rows(t, b["keys"])]
            elif b["type"] == "chart":
                headers, rr = chart_table(b["chart"], t["charts"].get(b["chart"]))
                rows += [([t["tenant_name"]] if multi else []) + r for r in rr]
            else:
                headers, rr = table_rows(b["table"], t["tables"].get(b["table"]))
                rows += [([t["tenant_name"]] if multi else []) + r for r in rr]
        if multi:
            headers = ["Cliente"] + headers
        _write_sheet(wb.create_sheet(_sheet_name(title, used)), headers, rows)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- CSV


def to_csv(report: dict) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["Relatório", _safe(report["name"])])
    w.writerow(["Período", f'{_d(report["period"]["from"])} a {_d(report["period"]["to"])}'])
    if report.get("compare"):
        w.writerow(["Comparação", f'{_d(report["compare"]["from"])} a {_d(report["compare"]["to"])}'])
    if any(t.get("is_demo") for t in report["tenants"]):
        w.writerow(["Atenção", "DADOS DE DEMONSTRAÇÃO — valores fictícios"])

    def num(v):
        if isinstance(v, float):
            return f"{v:.2f}".replace(".", ",")
        return _safe(v)

    for b in report["config"]["blocks"]:
        w.writerow([])
        w.writerow([_safe(_block_title(b))])
        if b["type"] == "text":
            w.writerow([_safe(b.get("text") or "")])
            continue
        header_done = False
        for t in report["tenants"]:
            if b["type"] == "kpis":
                headers = ["Indicador", "Valor", "Período anterior", "Variação (%)"]
                rows = [[label, cur, prev, delta] for label, cur, prev, delta, _ in kpi_rows(t, b["keys"])]
            elif b["type"] == "chart":
                headers, rows = chart_table(b["chart"], t["charts"].get(b["chart"]))
            else:
                headers, rows = table_rows(b["table"], t["tables"].get(b["table"]))
            if not header_done:
                w.writerow(["Cliente"] + headers)
                header_done = True
            for r in rows:
                w.writerow([_safe(t["tenant_name"])] + [num(v) for v in r])
    return ("\ufeff" + out.getvalue()).encode("utf-8")
