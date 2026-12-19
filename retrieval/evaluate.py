"""Measure retrieval on its own: is the deciding clause in the top 1 and the top 5?

"Top 5" counts the pinned chunks first, then the search results. "In evidence" counts everything passed to the answer writer.

python -m retrieval.evaluate            every stage, on our own questions and on the kit's
python -m retrieval.evaluate --misses   also list the questions the full pipeline misses
"""
import argparse
import json
import time

from ingestion.config import REPO_DIR

from .pipeline import STAGES, retrieve


def own_questions():
    return [json.loads(line) for line in open(REPO_DIR / "eval" / "retrieval_questions.jsonl", encoding="utf-8")]


def kit_questions():
    """The kit's questions that a document decides. Payable amounts, refusals and counts come from the database."""
    questions = {row["id"]: row for row in map(json.loads, open(REPO_DIR / "scenarios" / "questions.jsonl", encoding="utf-8"))}
    rows, earlier = [], {}
    for key in map(json.loads, open(REPO_DIR / "scenarios" / "key.jsonl", encoding="utf-8")):
        expect, asked = key["expect"], questions[key["id"]]
        cite = expect.get("cite") or [[source] for source in expect.get("sources", []) if source != "database"]
        history = [earlier[asked["conversation_id"]]] if asked["conversation_id"] in earlier else []
        earlier[asked["conversation_id"]] = asked["question"]
        earlier.pop(None, None)
        if cite and not expect.get("refused") and "amount" not in expect or key["id"] in ("D7", "E11", "F1", "F6", "F7"):
            rows.append({**asked, "cite": cite, "source_type": "kit", "history": history})
    return [row for row in rows if row["id"] != "E7a"]  # the SIU file needs its password


def rank_of(row, stage, k=5):
    found = retrieve(row["question"], row["user"], k=k, stage=stage, history=row.get("history", ()))

    def right(hit):
        return any(all(part.lower() in hit["citation"].lower() for part in parts) for parts in row["cite"])

    rank = next((place for place, hit in enumerate((found.pinned + found.hits)[:k], 1) if right(hit)), None)
    return rank, any(right(hit) for hit in found.evidence), found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--misses", action="store_true")
    args = parser.parse_args()
    for name, rows in (("Our questions", own_questions()), ("Kit questions", kit_questions())):
        print(f"\n{name} ({len(rows)})\n{'stage':<10}{'top 1':>12}{'top 5':>12}{'in evidence':>13}{'chunks':>8}{'seconds':>9}")
        for stage in STAGES:
            started = time.time()
            results = [(row, *rank_of(row, stage)) for row in rows]
            seconds = (time.time() - started) / len(rows)
            counts = [sum(rank == 1 for _, rank, _, _ in results), sum(bool(rank) for _, rank, _, _ in results),
                      sum(link for _, _, link, _ in results)]
            chunks = sum(len(found.evidence) for *_, found in results) / len(rows)
            print(f"{stage:<10}" + "".join(f"{n:>5} ({n / len(rows):>4.0%})" for n in counts) + f"{chunks:>9.1f}{seconds:>9.2f}")
        kinds = sorted({row["source_type"] for row in rows})
        if len(kinds) > 1:
            print("full, top 5 by source: " + ", ".join(
                f"{kind} {sum(bool(r[1]) for r in results if r[0]['source_type'] == kind)}/{sum(r[0]['source_type'] == kind for r in results)}"
                for kind in kinds))
        for row, rank, link, found in results if args.misses else []:
            if not rank:
                print(f"  {row['id']} {'(in evidence) ' if link else ''}{row['question'][:80]}\n     wanted {row['cite']}\n     got    "
                      + "; ".join(hit["citation"] for hit in found.evidence))


if __name__ == "__main__":
    main()
