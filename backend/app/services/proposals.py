"""Propostas comerciais: cálculo de totais (IVA e descontos) e exportação em PDF."""
import io
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .report_catalog import fmt_value
from .report_export import DARK, LIGHT, ORANGE, _esc, _styles

VAT_RATES = (Decimal("0"), Decimal("6"), Decimal("13"), Decimal("23"))
CENT = Decimal("0.01")
STATUS_LABELS = {"rascunho": "Rascunho", "enviada": "Enviada", "aceite": "Aceite", "recusada": "Recusada",
                 "expirada": "Expirada"}


def q2(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def compute(items: list[dict]) -> tuple[list[dict], dict]:
    """Normaliza as linhas e devolve (linhas, totais). Valores em Decimal arredondados ao cêntimo por linha."""
    out, subtotal, discount, vat = [], Decimal(0), Decimal(0), Decimal(0)
    for it in items:
        qty = Decimal(str(it["quantity"]))
        price = Decimal(str(it["unit_price"]))
        disc_pct = Decimal(str(it.get("discount_pct") or 0))
        rate = Decimal(str(it.get("vat_rate", 23)))
        gross = q2(qty * price)
        disc = q2(gross * disc_pct / 100)
        net = gross - disc
        line_vat = q2(net * rate / 100)
        subtotal += gross
        discount += disc
        vat += line_vat
        out.append({"description": it["description"], "quantity": float(qty), "unit_price": float(price),
                    "discount_pct": float(disc_pct), "vat_rate": float(rate), "net": float(net),
                    "vat": float(line_vat), "total": float(net + line_vat)})
    totals = {"subtotal": subtotal, "discount_total": discount, "vat_total": vat,
              "total": subtotal - discount + vat}
    return out, totals


def effective_status(status: str, valid_until: date | None, today: date) -> str:
    if status == "enviada" and valid_until and valid_until < today:
        return "expirada"
    return status


def _num(v: float) -> str:
    s = f"{v:,.2f}".replace(",", " ").replace(".", ",")
    return s[:-3] if s.endswith(",00") else s


def to_pdf(p: dict, tenant_name: str, contact: dict, is_demo: bool) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f'Proposta {p["number"]}', author=tenant_name)
    width = A4[0] - 32 * mm

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setStrokeColor(ORANGE)
        canvas.line(16 * mm, 11 * mm, A4[0] - 16 * mm, 11 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(DARK)
        canvas.drawString(16 * mm, 7 * mm, f"{tenant_name} · Proposta {p['number']}")
        canvas.drawRightString(A4[0] - 16 * mm, 7 * mm, f"Página {_doc.page}")
        canvas.restoreState()

    d = lambda v: date.fromisoformat(v).strftime("%d/%m/%Y") if v else "—"  # noqa: E731
    story = [Paragraph(_esc(tenant_name), st["sub"]),
             Paragraph(f'Proposta {_esc(p["number"])}', st["title"]),
             Paragraph(_esc(p["title"]), st["h3"])]
    if is_demo:
        story.append(Paragraph("DADOS DE DEMONSTRAÇÃO — documento fictício.", st["demo"]))
    line = Table([[""]], colWidths=[width], rowHeights=[2])
    line.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ORANGE)]))
    story += [line, Spacer(1, 6)]

    client_lines = [contact.get("name") or "—"]
    for k in ("company", "nif", "email", "phone", "location"):
        if contact.get(k):
            client_lines.append(("NIF " if k == "nif" else "") + contact[k])
    info = Table([
        [Paragraph("<b>Cliente</b><br/>" + "<br/>".join(_esc(x) for x in client_lines), st["body"]),
         Paragraph(f'<b>Data</b>: {d(p["issue_date"])}<br/><b>Válida até</b>: {d(p["valid_until"])}<br/>'
                   f'<b>Estado</b>: {STATUS_LABELS.get(p["status"], p["status"])}', st["body"])],
    ], colWidths=[width * 0.6, width * 0.4])
    info.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [info, Spacer(1, 10)]

    rows = [["Descrição", "Qtd.", "Preço unit.", "Desc.", "IVA", "Total s/ IVA"]]
    for it in p["items"]:
        rows.append([Paragraph(_esc(it["description"]), st["body"]), _num(it["quantity"]),
                     fmt_value(it["unit_price"], "eur"), f'{_num(it["discount_pct"])} %' if it["discount_pct"] else "—",
                     f'{_num(it["vat_rate"])} %', fmt_value(it["net"], "eur")])
    t = Table(rows, colWidths=[width * 0.40, width * 0.08, width * 0.15, width * 0.09, width * 0.10, width * 0.18],
              repeatRows=1)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), LIGHT),
        ("BACKGROUND", (0, 0), (-1, 0), DARK), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 1), (-1, -1), 0.25, LIGHT),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [t, Spacer(1, 8)]
    tot = [["Subtotal", fmt_value(p["subtotal"], "eur")]]
    if p["discount_total"]:
        tot.append(["Descontos", "−" + fmt_value(p["discount_total"], "eur")])
    tot += [["IVA", fmt_value(p["vat_total"], "eur")], ["Total", fmt_value(p["total"], "eur")]]
    tt = Table(tot, colWidths=[width * 0.2, width * 0.2], hAlign="RIGHT")
    tt.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, -1), (-1, -1), 11), ("LINEABOVE", (0, -1), (-1, -1), 1, ORANGE),
        ("TEXTCOLOR", (1, -1), (1, -1), ORANGE),
    ]))
    story += [tt, Spacer(1, 12)]
    for label, key in (("Observações", "notes"), ("Condições", "terms")):
        if p.get(key):
            story.append(Paragraph(label, st["h3"]))
            story += [Paragraph(_esc(x).replace("\n", "<br/>"), st["body"]) for x in p[key].split("\n\n")]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
