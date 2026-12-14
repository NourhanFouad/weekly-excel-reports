"""Reading the sales spreadsheet: date, product, quantity, price, customer."""

import csv
import io
import re
from datetime import datetime

COLUMNS = {
    "sold_on": {"date", "day", "sold on", "sold_on", "التاريخ", "تاريخ"},
    "product": {"product", "item", "name", "الصنف", "المنتج"},
    "quantity": {"quantity", "qty", "units", "الكمية"},
    "unit_price": {"price", "unit price", "unit_price", "amount", "السعر", "سعر"},
    "customer": {"customer", "client", "buyer", "العميل"},
}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d")
NUMBER = re.compile(r"[-+]?\d[\d\s,.]*")


def parse_date(value):
    text = str(value or "").strip().split("T")[0].split(" ")[0]
    if not text:
        raise ValueError("no date")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"bad date {text!r}")


def parse_money(value):
    match = NUMBER.search(str(value or "").replace("\u00a0", " "))
    if not match:
        raise ValueError("no price")
    return int(round(float(match.group(0).replace(" ", "").replace(",", "")) * 100))


def parse_quantity(value):
    match = NUMBER.search(str(value or ""))
    if not match:
        raise ValueError("no quantity")
    return int(float(match.group(0).replace(",", "")))


def map_columns(header):
    mapping = {}
    for index, raw in enumerate(header):
        label = str(raw or "").strip().lower()
        for field, names in COLUMNS.items():
            if label in names and field not in mapping:
                mapping[field] = index
    return mapping


def read_rows(filename, payload):
    lower = (filename or "").lower()
    if lower.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
        rows = [list(row) for row in workbook.active.iter_rows(values_only=True)]
    elif lower.endswith((".csv", ".txt")):
        rows = [row for row in csv.reader(io.StringIO(payload.decode("utf-8-sig", errors="replace")))]
    else:
        raise ValueError("Only .csv and .xlsx files are supported.")
    if not rows:
        return [], []
    return [str(cell or "").strip() for cell in rows[0]], rows[1:]


def parse_sheet(filename, payload):
    header, rows = read_rows(filename, payload)
    if not header:
        return [], 0
    mapping = map_columns(header)
    missing = [field for field in ("sold_on", "product", "quantity", "unit_price") if field not in mapping]
    if missing:
        raise ValueError("Missing column(s): " + ", ".join(missing))

    parsed = []
    skipped = 0
    for row in rows:
        def cell(field):
            index = mapping.get(field)
            if index is None or index >= len(row):
                return ""
            return row[index]

        try:
            sold_on = parse_date(cell("sold_on"))
            product = str(cell("product")).strip()
            if not product:
                raise ValueError("no product")
            quantity = parse_quantity(cell("quantity"))
            price = parse_money(cell("unit_price"))
            if quantity <= 0:
                raise ValueError("quantity must be positive")
        except ValueError:
            skipped += 1
            continue
        parsed.append({"sold_on": sold_on, "product": product[:80], "quantity": quantity,
                       "unit_price_cents": price, "customer": str(cell("customer") or "").strip()[:60]})
    return parsed, skipped
