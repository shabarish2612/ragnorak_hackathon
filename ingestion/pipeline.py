"""The whole pipeline: filter -> parse -> mask -> chunk -> store."""
from datetime import date, timedelta

from . import config
from .chunker import Chunk, references, split, stub_chunk
from .file_filter import select_files
from .masking import mask
from .parsers import SkipFile, parse
from .spreadsheets import split_workbook

DATE_FIELDS = ("policy_start", "effective", "loss", "intimated")
COPIED_FIELDS = ("type", "authority", "status", "region", "access", "topic", "claim_no", "garage_id", "withdrawn_by",
                 "withdraws", "note", "heading", "amends", "amended_by", "garage_event", "cashless", "corrected_by", "also_in")
EARLIEST, LATEST = 0, 99991231


def as_number(value) -> int:
    """2026-10-01 becomes 20261001, because Chroma can only compare numbers."""
    return int(f"{value:%Y%m%d}") if isinstance(value, date) else int(value)


def read_documents(strict=True, log=print) -> list[dict]:
    """Every chunk, ready to store: {"id", "text", "metadata"}."""
    selected = select_files(config.docs_dir(), config.MANIFEST_PATH, strict)
    chunks = []
    for path, meta in selected["ingest"]:
        try:
            chunks += [(chunk, meta) for chunk in read_file(path, meta)]
        except SkipFile as reason:
            log(f"skipped  {meta['source_path']}: {reason}")
    chunks += [(stub_chunk(meta), meta) for _path, meta in selected["stub"]]
    for path, _meta in selected["unknown"]:
        log(f"unknown  {path.name}: not in the manifest, so not indexed")

    chunks = drop_repeated_notices(mark_corrections(chunks))
    log("files    " + ", ".join(f"{len(files)} {name}" for name, files in selected.items()))
    return number_ids([to_record(chunk, meta) for chunk, meta in chunks])


def read_file(path, meta) -> list[Chunk]:
    if meta["parser"].startswith("xlsx"):
        return split_workbook(path, meta)
    return split(parse(path, meta["parser"]), meta)


def mark_corrections(chunks):
    """A bulletin can correct an earlier one. Mark the wrong notice, so that nobody answers from it."""
    for correction, source in chunks:
        wrong_date = correction.meta.get("corrects_date")
        for chunk, _meta in chunks if wrong_date else []:
            if chunk.meta.get("garage_id") == correction.meta["garage_id"] and chunk.meta.get("effective_from") == wrong_date:
                chunk.meta.update(status="corrected", corrected_by=source["source_file"])
    return chunks


def drop_repeated_notices(chunks):
    """Bulletins repeat the same reminders. Keep the first copy and list the others, so they do not crowd a search."""
    kept, first = [], {}
    for chunk, meta in chunks:
        if meta["type"] == "bulletin":
            if chunk.text in first:
                original = first[chunk.text]
                original.meta["also_in"] = ", ".join(filter(None, [original.meta.get("also_in"), meta["source_file"]]))
                continue
            first[chunk.text] = chunk
        kept.append((chunk, meta))
    return kept


def to_record(chunk: Chunk, meta: dict) -> dict:
    merged = {**meta, **chunk.meta}
    if "effective_until" in merged:
        merged["effective_to"] = merged["effective_until"] - timedelta(days=1)
    if "intimated_before" in merged:
        merged["intimated_to"] = merged["intimated_before"] - timedelta(days=1)
    section = chunk.clause.removeprefix("section ").split(".")[0]
    if section in meta.get("staff_only_sections", []):
        merged["access"] = "staff"

    title = document_title(merged)
    text = mask(chunk.text.strip())
    metadata = {name: merged[name] for name in COPIED_FIELDS if merged.get(name) not in (None, "")}
    metadata.update(
        source_file=merged["source_file"], source_path=merged["source_path"], title=title, clause=chunk.clause,
        citation=f"{merged['source_file']}, {chunk.clause}", page=chunk.page, version=str(merged.get("version", "")),
        references=", ".join(references(text)), cities=", ".join(merged.get("cities", [])),
        text=text, context=mask(chunk.context),
    )
    for name in DATE_FIELDS:
        metadata[f"{name}_from"] = as_number(merged.get(f"{name}_from", EARLIEST))
        metadata[f"{name}_to"] = as_number(merged.get(f"{name}_to", LATEST))
    heading = f"{merged['heading']}\n" if merged.get("heading") and merged["heading"] not in text else ""
    return {"text": f"{title}, {chunk.clause}\n{heading}{text}", "metadata": metadata}


def document_title(meta) -> str:
    stem = meta["source_file"].rsplit(".", 1)[0]
    return " ".join(part for part in stem.replace("_", " ").split() if part != "scanned").lstrip("0123456789 ") or stem


def number_ids(records):
    seen = {}
    for record in records:
        name = f"{record['metadata']['source_path']}#{record['metadata']['clause']}"
        seen[name] = seen.get(name, 0) + 1
        record["id"] = name if seen[name] == 1 else f"{name} ({seen[name]})"
    return records
