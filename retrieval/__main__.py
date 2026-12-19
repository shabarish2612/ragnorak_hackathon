"""python -m retrieval "question" [--user CU-10006] [--role customer]"""
import argparse

from . import retrieve

parser = argparse.ArgumentParser(prog="python -m retrieval")
parser.add_argument("question")
parser.add_argument("--user", default="ST-003")
parser.add_argument("--role", default="claims_executive")
args = parser.parse_args()

found = retrieve(args.question, {"id": args.user, "role": args.role})
question = found.question
print(f"policy start {question.policy_start}, date {question.on_date}, region {question.region}, denied {question.denied}")
for name in ("pinned", "hits", "linked"):
    for hit in getattr(found, name):
        print(f"{name:<7} {hit['citation']}  [{hit['metadata']['status']}]  {hit.get('why', '')}\n        {hit['text'][:150]!r}")
