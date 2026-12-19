"""python -m ingestion build | search "question" [--role claims_executive]"""
import argparse

from . import build, search

parser = argparse.ArgumentParser(prog="python -m ingestion")
commands = parser.add_subparsers(dest="command", required=True)
build_args = commands.add_parser("build", help="read the documents and replace the vector store")
build_args.add_argument("--allow-unknown", action="store_true", help="skip files missing from the manifest instead of stopping")
search_args = commands.add_parser("search", help="try a question")
search_args.add_argument("question")
search_args.add_argument("--role", default="claims_executive")
search_args.add_argument("-k", type=int, default=5)
args = parser.parse_args()

if args.command == "build":
    for name, count in build(strict=not args.allow_unknown).items():
        print(f"stored   {count} chunks in {name}")
else:
    for hit in search(args.question, role=args.role, k=args.k):
        print(f"{hit['distance']:.3f}  {hit['citation']}  [{hit['metadata']['status']}]\n       {hit['text'][:200]!r}")
