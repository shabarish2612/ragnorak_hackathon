"""Step 2: turn a file into lines of text. Every parser returns a list of (page, line); a table row is "a | b | c"."""
import csv
import os
import re
from pathlib import Path

from .transcripts import get_transcript

Line = tuple[int, str]


class SkipFile(Exception):
    """The file cannot be read here, for a known reason. The build reports it and carries on."""


def parse(path, parser: str) -> list[Line]:
    return PARSERS[parser](Path(path))


def _cell(value) -> str:
    return re.sub(r"\s*\n\s*", " ", re.sub(r"-\n", "-", str(value if value is not None else ""))).strip()


def _table_rows(table) -> list[str]:
    """Rows as "a | b | c", without the columns and rows that are empty throughout."""
    rows = [[_cell(cell) for cell in row] for row in table]
    used = [i for i in range(len(rows[0])) if any(row[i] for row in rows)]
    return [" | ".join(row[i] for i in used) for row in rows if any(row)]


def _pdf_lines(pdf) -> list[Line]:
    lines = []
    for number, page in enumerate(pdf, 1):
        tables = page.find_tables().tables
        pending = sorted(tables, key=lambda table: table.bbox[1])

        def flush(until):
            while pending and pending[0].bbox[1] <= until:
                lines.extend((number, row) for row in _table_rows(pending.pop(0).extract()))

        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                x0, y0, x1, y1 = line["bbox"]
                middle = (y0 + y1) / 2
                if any(t.bbox[0] <= (x0 + x1) / 2 <= t.bbox[2] and t.bbox[1] <= middle <= t.bbox[3] for t in tables):
                    continue
                flush(y0)
                text = "".join(span["text"] for span in line["spans"]).strip()
                if text:
                    lines.append((number, text))
        flush(float("inf"))
    return lines


def parse_pdf(path: Path) -> list[Line]:
    import pymupdf

    with pymupdf.open(path) as pdf:
        return _pdf_lines(pdf)


def parse_encrypted_pdf(path: Path) -> list[Line]:
    import pymupdf

    password = os.environ.get("SIU_PDF_PASSWORD")
    with pymupdf.open(path) as pdf:
        if pdf.needs_pass:
            if not password:
                raise SkipFile("SIU_PDF_PASSWORD is not set")
            if not pdf.authenticate(password):
                raise SkipFile("SIU_PDF_PASSWORD does not open this file")
        return _pdf_lines(pdf)


def parse_docx(path: Path) -> list[Line]:
    """Reads the document as issued: a tracked insertion is ignored and a tracked deletion is kept (manual 2.4)."""
    import docx
    from docx.oxml.ns import qn

    lines = []
    for paragraph in docx.Document(str(path)).element.body.iter(qn("w:p")):
        parts = []
        for node in paragraph.iter(qn("w:t"), qn("w:delText")):
            if not any(parent.tag == qn("w:ins") for parent in node.iterancestors()):
                parts.append(node.text or "")
        if "".join(parts).strip():
            lines.append((1, "".join(parts).strip()))
    return lines


def parse_text(path: Path) -> list[Line]:
    return [(1, line.rstrip()) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def parse_csv(path: Path) -> list[Line]:
    with open(path, encoding="utf-8-sig", newline="") as file:
        return [(number, " | ".join(_cell(cell) for cell in row)) for number, row in enumerate(csv.reader(file))]


def _transcript_lines(engine: str):
    def read(path: Path) -> list[Line]:
        return [(1, line.strip()) for line in get_transcript(path, engine).splitlines() if line.strip()]

    return read


def parse_pdf_and_ocr(path: Path) -> list[Line]:
    """The PDF's own text, then what OCR finds that the text layer lacks (a table that is an image)."""
    own = parse_pdf(path)
    return own + _transcript_lines("ocr")(path)


PARSERS = {
    "text": parse_pdf,
    "text+ocr": parse_pdf_and_ocr,
    "ocr": _transcript_lines("ocr"),
    "ocr_force": _transcript_lines("ocr"),  # the embedded text layer is wrong, so only the page image is read
    "vision": _transcript_lines("vision"),
    "audio": _transcript_lines("audio"),
    "encrypted_pdf": parse_encrypted_pdf,
    "docx": parse_docx,
    "markdown": parse_text,
    "csv": parse_csv,
    # xlsx and xlsx_formulas are read cell by cell in spreadsheets.py
}
