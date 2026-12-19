"""Step 3: cut a document at its own clause numbers, so that one chunk is one citable rule.

Each splitter takes the parsed lines and the file's manifest entry and returns a list of Chunk.
To support a new document type, write a splitter and add it to SPLITTERS.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime

CLAIM_NO = re.compile(r"CL-\d{2}-\d{7}")
GARAGE_ID = re.compile(r"\bG-\d{3}\b")
LONG_DATE = r"\d{1,2} [A-Z][a-z]+ \d{4}"
REFERENCE = re.compile(
    r"LS/CL/\d{4}/\d{2}|Annexure [A-E]|Schedule [A-C]|\bE-\d{2}\b"
    r"|(?:[Cc]lause|[Ee]xception|[Ss]ections?|[Ss]ee|[Dd]efinition|SOP section) [A-Z]?\d{1,2}(?:\.\d{1,2})?[A-Z]?"
)
PAGE_FURNITURE = re.compile(
    r"^(LaneSure General Insurance Limited.*|.*Fictional document created for.*|.*is not a real company\.?|real company\."
    r"|General Insurance is not a real company\.|Insurance is not a real company\.|Page \d+ of \d+"
    r"|(Policy wording|Add-on wording|Guideline|Policy|Brochure) LS-.*|Claims Department|Corporate Office, Pune)$",
    re.IGNORECASE,
)
BULLETIN_FILLER = re.compile(
    r"canteen|customer satisfaction|training on|joined the .* desk|claims system will be updated|backlog in .* cleared",
    re.IGNORECASE,
)


@dataclass
class Chunk:
    clause: str  # how a citation names it, such as "clause F1"
    text: str
    page: int = 1
    context: str = ""  # the whole parent text, when a chunk is only one paragraph of a short document
    meta: dict = field(default_factory=dict)  # overrides the file's manifest values


def to_date(text: str):
    return datetime.strptime(text, "%d %B %Y").date()


def references(text: str) -> list[str]:
    return sorted(set(REFERENCE.findall(text)))


def join(lines: list[str]) -> str:
    """Undo line wrapping, but keep each table row on its own line."""
    text = ""
    for line in lines:
        if not text:
            text = line
        elif " | " in line or " | " in text.rsplit("\n", 1)[-1]:
            text += "\n" + line
        elif re.search(r"\w-$", text):
            text += line
        else:
            text += " " + line
    return text


def _body(lines):
    return [(page, line) for page, line in lines if not PAGE_FURNITURE.match(line)]


def _cut(lines, start):
    """Group lines into [label, page, lines]. start(line) returns (label, first_line) when a new chunk begins."""
    groups = [["introduction", 1, []]]
    for page, line in lines:
        found = start(line)
        if found:
            groups.append([found[0], page, [found[1]] if found[1] else []])
        else:
            groups[-1][2].append(line)
    return [group for group in groups if group[2]]


def split_wording(lines, meta):
    """Policy wordings, add-ons, guidelines and the grievance policy: clauses such as F1 or C4A, then schedules."""
    heading, chunks, current = "", [], Chunk("introduction", "")
    buffer = []

    def close():
        if buffer:
            current.text = join(buffer)
            chunks.append(current)

    for page, line in _body(lines):
        clause = re.match(r"^([A-Z]\d{1,2}[A-Z]?)(?:\s+(.*))?$", line)
        schedule = re.match(r"^(Schedule [A-Z]): ", line)
        if re.match(r"^(Part [A-Z]\. |\d{1,2}\. |.* add-on \(code \w+\)$)", line):
            heading = line
            close()
            buffer, current = [], Chunk("introduction", "", page)
        elif clause or schedule:
            close()
            label = f"clause {clause[1]}" if clause else schedule[1]
            current = Chunk(label, "", page, meta={"heading": line if schedule else heading})
            buffer = [line] if schedule else [clause[2]] if clause[2] else []
        else:
            buffer.append(line)
    close()
    return chunks


def split_numbered(lines, meta):
    """Circulars, regional memos and the rate addendum: numbered paragraphs under a subject line."""
    lines = _body(lines)
    groups = _cut(lines, lambda line: (m := re.match(r"^\.?(\d{1,2})\. ?(.+)", line)) and (f"paragraph {m[1]}", m[2])
                  or ((m := re.match(r"^(?:Revised )?(Schedule [A-Z])\b.*", line)) and (m[1], line)) or None)
    whole = "\n".join(f"{label}: {join(text)}" for label, _page, text in groups)
    head = [line for _page, line in lines if re.match(r"^(Subject|To):", line)]
    heading = " ".join(reversed(head))
    paragraphs = [group for group in groups if group[0] != "introduction"] or groups
    chunks = []
    for label, page, text in paragraphs:
        text = [line for line in text if not re.match(r"^(Head of Claims|Regional Claims Head.*|HEAD OF CLAIMS?|LaneSure|CLAIMS DEPT?|R\. ?Kulkarni)$", line)]
        chunks.append(Chunk(label, join(text), page, whole, {"heading": heading}))
    return chunks


def split_manual(lines, meta):
    """The Motor Claims Manual: sections such as 7.3, annexures, and one chunk for each endorsement."""
    lines = _body(lines)
    first = next(i for i, (_page, line) in enumerate(lines) if re.match(r"^1\. ", line))  # skip the contents table
    heading, chunks, rows_seen, footnote = "", [], set(), False

    def add(label, text, page, **extra):
        chunks.append(Chunk(label, text, page, meta={"heading": heading, **extra}))

    for page, line in lines[first:]:
        section = re.match(r"^(\d{1,2}\.\d{1,2})(?:\s+(.*))?$", line)
        if section and section[1].split(".")[0] != heading.split(".")[0]:
            section = None  # a wrapped line that happens to start with a reference, such as "1.14 does."
        annexure = re.match(r"^(Annexure [A-Z]): ", line)
        situation = re.match(r"^(Situation [A-Z])$", line)
        endorsement = re.match(r"^E-\d{2} \| ", line)
        if line.startswith("†"):
            footnote = True
            _append_footnote(chunks, line)
        elif re.match(r"^\d{1,2}\. [A-Z]", line):
            heading, footnote = line, False
            add(f"section {line.split('.')[0]}", "", page)  # any text before the first numbered section
        elif annexure:
            heading, footnote = line, False
            add(annexure[1], "", page)
        elif section:
            footnote = False
            add(f"section {section[1]}", section[2] or "", page)
        elif situation:
            add(f"Annexure B, {situation[1]}", "", page)
        elif line.startswith("Q. "):
            add("Annexure D", line, page)
        elif endorsement:
            add(*_endorsement(line), page=page, **_endorsement_dates(line))
        elif " | " in line:
            if line in rows_seen or line.startswith(("No. | ", "Claim type | ")):
                continue
            rows_seen.add(line)
            kind = line.split(" | ")[0]
            if heading.startswith("Annexure A") and chunks[-1].meta.get("group") != kind:
                add("Annexure A", f"Documents for claim type: {kind}", page, group=kind)
            elif line.startswith(("City | ", "Part | ")):
                add("Annexure E", "", page)
            chunks[-1].text += "\n" + line
        elif footnote:
            chunks[footnote_index(chunks)].text += " " + line
        else:
            chunks[-1].text = join([text for text in (chunks[-1].text, line) if text])

    chunks = _merge_annexure_a([chunk for chunk in chunks if chunk.text.strip()])
    for chunk in chunks:
        if chunk.clause == "Annexure E":  # its two tables are read as one, which leaves blank columns
            chunk.text = re.sub(r" \|(?= *(\||$))", "", chunk.text, flags=re.MULTILINE)
    _link_endorsements(chunks)
    return chunks


def footnote_index(chunks):
    return next(i for i in range(len(chunks) - 1, -1, -1) if "†" in chunks[i].text)


def _append_footnote(chunks, line):
    chunks[footnote_index(chunks)].text += "\n" + line


def _merge_annexure_a(chunks):
    """The table repeats across pages, so its claim types come back in pieces. Put each type together again."""
    merged, by_group = [], {}
    for chunk in chunks:
        group = chunk.meta.pop("group", None)
        if group in by_group:
            by_group[group].text += "\n" + chunk.text.split("\n", 1)[1]
        else:
            merged.append(chunk)
            if group:
                by_group[group] = chunk
    return merged


def _endorsement(row):
    number, amends, change, effective, status = row.split(" | ")
    amended = amends if amends.startswith("Annexure") else f"section {amends}"
    text = f"Endorsement {number} amends {amended}: {change.rstrip('.')}. Effective {effective}. Status: {status}."
    return f"Annexure C, {number}", text


def _endorsement_dates(row):
    _number, amends, _change, effective, status = row.split(" | ")
    meta = {"amends": amends, "effective_from": to_date(effective), "status": status.split(",")[0].split()[0].lower()}
    if meta["status"] == "approved":
        meta["status"] = "in_force"
    withdrawn = re.search(LONG_DATE, status)
    if withdrawn:
        meta["effective_until"] = to_date(withdrawn[0])  # the first day it no longer applies
    return meta


def _link_endorsements(chunks):
    """Point each amended section at its endorsements, so a search that finds 7.3 also leads to E-07."""
    for endorsement in [chunk for chunk in chunks if "amends" in chunk.meta]:
        amends, number = endorsement.meta["amends"], endorsement.clause.split(", ")[1]
        for chunk in chunks:
            if chunk.clause in (f"section {amends}", amends):
                chunk.meta["amended_by"] = ", ".join(filter(None, [chunk.meta.get("amended_by"), number]))


def split_sections(lines, meta):
    """The SOP: one chunk for each numbered section."""
    groups = _cut(_body(lines), lambda line: (m := re.match(r"^(\d{1,2})\. (.+)", line)) and (f"section {m[1]}", line))
    return [Chunk(label, "\n".join(text), page) for label, page, text in groups]


def split_faq(lines, meta):
    groups = _cut(_body(lines), lambda line: (m := re.match(r"^\*\*(.+)\*\*$", line)) and (f"question: {m[1]}", m[1]))
    return [Chunk(label, " ".join(text), page) for label, page, text in groups if label != "introduction"]


def split_calls(lines, meta):
    groups = _cut(_body(lines), lambda line: (m := re.match(r"^## (Call \d+)(.*)", line)) and (m[1], m[1] + m[2]))
    return [Chunk(label, "\n".join(text), page) for label, page, text in groups if label != "introduction"]


def split_bulletin(lines, meta):
    """One chunk for each notice. Garage notices also carry the garage, the new status and the date it starts."""
    issued = datetime.strptime(re.search(r"\d{4}-\d{2}-\d{2}", meta["source_file"])[0], "%Y-%m-%d").date()
    notices = [line[2:] for _page, line in lines if line.startswith("- ")]
    chunks = []
    for number, text in enumerate(notices, 1):
        if not BULLETIN_FILLER.search(text):
            chunks.append(Chunk(f"item {number}", text, meta={"effective_from": issued, **_garage_event(text)}))
    return chunks


def _garage_event(text):
    garage, date = re.search(r"garage (G-\d{3})", text), re.search(rf"[Ff]rom ({LONG_DATE})", text)
    if not garage or not date:
        return {}
    if "suspended" in text:
        event = "suspended"
    elif re.search(r"back in|returned to|joined", text):
        event = "cashless"
    else:
        return {}
    meta = {"garage_id": garage[1], "garage_event": event, "effective_from": to_date(date[1]), "topic": "garage_status"}
    wrong_date = re.search(rf"not ({LONG_DATE})", text)
    if text.startswith("Correction") and wrong_date:
        meta["corrects_date"] = to_date(wrong_date[1])
    return meta


def split_emails(lines, meta):
    """A header row, then one email on each row."""
    columns = lines[0][1].split(" | ")
    chunks = []
    for number, line in lines[1:]:
        row = dict(zip(columns, line.split(" | ", len(columns) - 1)))
        text = f"{row['subject']}. Sent {row['sent_on']}. {row['body']}"
        chunks.append(Chunk(f"row {number + 1}", text, meta={"claim_no": row["claim_no"]}))
    return chunks


def split_by_claim(lines, meta):
    """SIU summaries: a new chunk whenever a different claim number starts."""
    groups, current = [["introduction", 1, []]], None
    for page, line in _body(lines):
        claim = CLAIM_NO.search(line)
        if claim and claim[0] != current:
            current = claim[0]
            groups.append([f"claim {current}", page, []])
        groups[-1][2].append(line)
    return [Chunk(label, "\n".join(text), page, meta={"claim_no": label[6:]} if label.startswith("claim ") else {})
            for label, page, text in groups if text]


def split_whole(lines, meta):
    """Brochures, letters, notes, chats and recordings: short, so one chunk each."""
    labels = {".wav": "recording", ".jpg": "field note", ".png": "chat"}
    suffix = "." + meta["source_file"].rsplit(".", 1)[-1].lower()
    return [Chunk(labels.get(suffix, "page 1"), "\n".join(line for _page, line in _body(lines)))]


SPLITTERS = {
    "wording": split_wording,
    "guideline": split_wording,
    "policy": split_wording,
    "circular": split_numbered,
    "regional_memo": split_numbered,
    "rate_addendum": split_numbered,
    "manual": split_manual,
    "sop": split_sections,
    "faq": split_faq,
    "transcript": split_calls,
    "bulletin": split_bulletin,
    "siu": split_by_claim,
    "brochure": split_whole,
    "claim_evidence": split_whole,
}


def split(lines, meta) -> list[Chunk]:
    splitter = split_emails if meta["parser"] == "csv" else SPLITTERS[meta["type"]]
    return [chunk for chunk in splitter(lines, meta) if chunk.text.strip()]


def stub_chunk(meta) -> Chunk:
    subject = meta.get("claim_no") or meta.get("garage_id") or meta["source_file"]
    return Chunk("unreadable file", f"The file {meta['source_file']} about {subject} was received but cannot be read "
                 f"({meta['reason']}). Ask the sender for a fresh copy. Never infer what it says.", meta={"status": "unreadable"})
