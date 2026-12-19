"""Spreadsheets become chunks directly, because their rows and formulas matter more than their lines."""
import re
from decimal import ROUND_HALF_UP, Decimal

import openpyxl

from .chunker import Chunk

FORMULA = re.compile(r"^=ROUND\(([A-Z]+\d+)\*(\w+)!\$?([A-Z]+)\$?(\d+),0\)$")


def split_workbook(path, meta) -> list[Chunk]:
    book = openpyxl.load_workbook(path)
    if meta["type"] == "garage_register":
        return _garage_rows(book.worksheets[0])
    if meta["parser"] == "xlsx_formulas":
        return _labour_rows(book)
    return [_whole_sheet(sheet) for sheet in book if sheet.sheet_state == "visible"]


def _whole_sheet(sheet):
    rows = [" | ".join(str(cell) for cell in row if cell is not None) for row in sheet.iter_rows(values_only=True)]
    title = sheet.title.replace("_", " ")
    return Chunk(f"sheet {sheet.title}", f"{title}\n" + "\n".join(row for row in rows if row))


def _garage_rows(sheet):
    chunks = []
    for garage_id, name, city, cashless, since in sheet.iter_rows(min_row=3, max_col=5, values_only=True):
        if not re.match(r"G-\d{3}$", str(garage_id)):
            continue
        text = f"Garage {garage_id} {name}, {city}. Cashless: {cashless}. In the network since {since}. {sheet['A1'].value}."
        chunks.append(Chunk(f"sheet {sheet.title}, {garage_id}", text,
                            meta={"garage_id": garage_id, "cashless": cashless, "topic": "garage_status"}))
    return chunks


def _labour_rows(book):
    """The formula cells hold no saved values, so work them out: base rate x the tier multiplier in a hidden sheet."""
    sheet = book.worksheets[0]
    header = [str(cell.value) for cell in sheet[1]]
    chunks = []
    for row in sheet.iter_rows(min_row=2):
        if row[2].value is None:
            continue
        operation, unit, base = row[0].value, row[1].value, row[2].value
        rates = []
        for name, cell in zip(header[3:], row[3:]):
            rate, multiplier = _calculate(book, sheet, cell.value)
            rates.append(f"{name.replace(' (₹)', '')}: ₹{rate:,} (base ₹{base:,} x {multiplier})")
        text = f"Labour rate 2026 for {operation.lower()}, {unit}. " + "; ".join(rates) + "."
        chunks.append(Chunk(f"sheet {sheet.title}, {operation}", text, meta={"topic": "labour_rate"}))
    return chunks


def _calculate(book, sheet, formula):
    match = FORMULA.match(str(formula))
    if not match:
        raise ValueError(f"{sheet.title}: cannot work out the formula {formula!r}")
    base, multiplier = sheet[match[1]].value, book[match[2]][f"{match[3]}{match[4]}"].value
    exact = Decimal(str(base)) * Decimal(str(multiplier))
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP)), multiplier
