"""Index and query the local context playbooks from the command line."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__, contextmap, doctor, embeddings, indexer, retrieve, stats


def _print_stats(values: dict[str, int], stream=sys.stdout) -> None:
    print(
        "files={files} chunks={chunks} embedded={embedded} "
        "unchanged={unchanged} removed={removed}".format(**values),
        file=stream,
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(message)s")
    parser = argparse.ArgumentParser(prog="ctx", description="Local context search for Cursor rules and playbooks")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("reindex", help="re-read the playbook folders and embed changed sections")

    query = commands.add_parser("query", help="print the best matching sections for a task")
    query.add_argument("task")
    query.add_argument("--repo", default="")
    query.add_argument("--budget", type=int, default=4000, help="token budget for the output")
    query.add_argument("--lex", default="", help="exact terms the playbook should contain")
    query.add_argument("--vec", default="", help="one sentence in the playbook's own wording")

    section = commands.add_parser("section", help="print one full section")
    section.add_argument("path")
    section.add_argument("heading")

    generated_map = commands.add_parser("map", help="write the playbook map into Cursor's rules folder")
    generated_map.add_argument("--check", action="store_true")
    generated_map.add_argument("--empty", action="store_true", help="write the initial empty map when skipping import")

    commands.add_parser("doctor", help="check the install and explain what to fix")
    commands.add_parser("stats", help="show corpus size and tokens returned by fetches")
    commands.add_parser("fetch-model", help="download the embedding model (needs network, installer use)")

    args = parser.parse_args(argv)
    if args.command == "reindex":
        _print_stats(indexer.reindex())
        return 0
    if args.command == "query":
        text = retrieve.get_context(args.task, args.repo or None, args.budget, args.lex, args.vec)
        sys.stdout.write(text)
        stats.record(args.task, indexer.token_count(text))
        return 0
    if args.command == "section":
        sys.stdout.write(retrieve.get_section(args.path, args.heading))
        return 0
    if args.command == "map":
        return contextmap.run(check=args.check, empty=args.empty)
    if args.command == "doctor":
        return doctor.run()
    if args.command == "stats":
        sys.stdout.write(stats.report())
        return 0
    if args.command == "fetch-model":
        embeddings.fetch_model()
        print("embedding model and tokenizer cached")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
