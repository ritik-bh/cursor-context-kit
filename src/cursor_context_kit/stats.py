"""Measure what fetches cost, in tokens. No model calls, so it is free to run.

Compares what each fetch returned with the size of the whole playbook corpus. That is
the baseline an agent would pay if every playbook were pasted into context.
"""

from __future__ import annotations

import json
import time

from . import config, indexer, sources

BUDGET_NOTE = "each fetch is capped by --budget (default 4000 tokens)"


def _ledger_path():
    return config.ctx_home() / "fetch_ledger.json"


def _read_ledger() -> dict:
    path = _ledger_path()
    if not path.exists():
        return {"fetches": 0, "tokens_returned": 0, "last": None}
    return json.loads(path.read_text(encoding="utf-8"))


def record(task: str, tokens: int) -> None:
    """Add one fetch to the local ledger. The ledger stays on this machine."""
    ledger = _read_ledger()
    ledger["fetches"] += 1
    ledger["tokens_returned"] += tokens
    ledger["last"] = {"task": task[:200], "tokens": tokens, "at": int(time.time())}
    path = _ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def corpus() -> dict[str, int]:
    files = 0
    total = 0
    always_on = 0
    for _name, _path, text in sources.documents():
        meta, _body = indexer.parse_front_matter(text)
        tokens = indexer.token_count(text)
        files += 1
        total += tokens
        if meta["alwaysApply"]:
            always_on += tokens
    return {"files": files, "tokens": total, "always_on_tokens": always_on}


def report() -> str:
    size = corpus()
    ledger = _read_ledger()
    playbooks = size["tokens"] - size["always_on_tokens"]
    lines = [
        f"Playbooks in {config.context_dir()} and {config.cursor_rules_dir()}: {size['files']} files.",
        f"Whole corpus if pasted into context: {size['tokens']} tokens.",
        f"Always-on rules, loaded in every chat: {size['always_on_tokens']} tokens.",
        f"Playbook text that is searched instead of loaded: {playbooks} tokens.",
        f"Fetches recorded: {ledger['fetches']}, tokens returned in total: {ledger['tokens_returned']}.",
    ]
    if ledger["fetches"]:
        average = ledger["tokens_returned"] // ledger["fetches"]
        lines.append(f"Average tokens per fetch: {average} ({BUDGET_NOTE}).")
        lines.append(f"Each fetch returns about {round(100 * average / max(size['tokens'], 1))} percent of the corpus.")
    last = ledger["last"]
    if last:
        lines.append(f"Last fetch: {last['tokens']} tokens for: {last['task']}")
    return "\n".join(lines) + "\n"
