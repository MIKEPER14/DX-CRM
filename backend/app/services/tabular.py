"""Leitura e escrita de CSV/Excel para importação e exportação."""
import csv
import io
from datetime import date, datetime
from decimal import Decimal

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000


class TabularError(ValueError):
    pass


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise TabularError("Não foi possível ler o ficheiro (codificação desconhecida).")


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == datetime.min.time() else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def read_table(filename: str, raw: bytes) -> tuple[list[str], list[list[str]]]:
    """Devolve (cabeçalhos, linhas). Aceita .csv (separador ; ou ,) e .xlsx."""
    if len(raw) > MAX_BYTES:
        raise TabularError("O ficheiro excede 5 MB.")
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        except Exception:
            raise TabularError("Ficheiro Excel inválido.") from None
        ws = wb.worksheets[0]
        rows = [[_cell(c) for c in r] for r in ws.iter_rows(values_only=True)]
        wb.close()
    elif name.endswith(".csv") or name.endswith(".txt"):
        text = _decode(raw)
        sample = text[:5000]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
            delim = dialect.delimiter
        except csv.Error:
            delim = ";" if sample.count(";") > sample.count(",") else ","
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]
    else:
        raise TabularError("Formato não suportado. Use .csv ou .xlsx.")
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        raise TabularError("O ficheiro está vazio.")
    headers = [h.strip() or f"Coluna {i + 1}" for i, h in enumerate(rows[0])]
    data = rows[1:]
    if len(data) > MAX_ROWS:
        raise TabularError(f"O ficheiro tem {len(data)} linhas; o máximo por importação é {MAX_ROWS}.")
    width = len(headers)
    data = [(r + [""] * width)[:width] for r in data]
    return headers, data


def _safe(v) -> str | float | int:
    """Evita injeção de fórmulas em folhas de cálculo (=, +, -, @ no início)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Sim" if v else "Não"
    if isinstance(v, int | float):
        return v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v)
    s = str(v)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return s


def write_csv(headers: list[str], rows: list[list], delimiter: str = ";") -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, quoting=csv.QUOTE_MINIMAL)
    w.writerow(headers)
    for r in rows:
        w.writerow([_safe(v) for v in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM para o Excel reconhecer UTF-8


def write_xlsx(headers: list[str], rows: list[list], sheet: str = "Dados") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook(write_only=False)
    ws = wb.active
    ws.title = sheet[:31]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="151515")
    for r in rows:
        ws.append([_safe(v) for v in r])
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(max(len(h) + 2, 12), 40)
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
