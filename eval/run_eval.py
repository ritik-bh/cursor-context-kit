"""Check that realistic tasks retrieve the expected playbook section near the top.

Runs against examples/context with a temporary index, so it never reads or writes your own
playbooks or index. Each query is scored by the rank of its expected section among the blocks
that get_context packs, in the same order. Optional lex and vec fields pass the agent-written terms
that ctx query accepts as --lex and --vec. A query passes when that rank is within max_rank, the
rejected file is not in the top max_rank, and the packed output fits the token budget. Every
required query must pass. Queries marked known_gap are reported with their rank but not counted,
so a real miss stays visible.

Run from the repository root:  python eval/run_eval.py
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "context"
QUERIES = Path(__file__).resolve().parent / "queries.yaml"
REPORT = Path(__file__).resolve().parent / "last_report.md"
BUDGET = 4000
DEFAULT_MAX_RANK = 3


def _isolate() -> None:
    """Point every setting at the examples and a throwaway index. Models still come from CTX_HOME."""
    scratch = Path(tempfile.mkdtemp(prefix="ctx-eval-"))
    os.environ["CTX_CONTEXT_DIR"] = str(EXAMPLES)
    os.environ["CTX_RULES"] = str(scratch / "rules")
    os.environ["CTX_INDEX_DB"] = str(scratch / "index.db")
    os.environ.pop("CTX_CWD", None)
    os.environ.pop("CTX_RERANK", None)


def _rank(item: dict, blocks: list) -> int | None:
    # file may be one name or a list when the expected text can sit in either of two playbooks.
    files = item["file"] if isinstance(item["file"], list) else [item["file"]]
    for position, (_score, file_name, heading, body) in enumerate(blocks, start=1):
        if file_name not in files:
            continue
        text = f"{heading}\n{body}"
        if any(expected in text for expected in item["expect_any"]):
            return position
    return None


def main() -> int:
    _isolate()
    # Imported after _isolate so config reads the eval settings.
    sys.path.insert(0, str(ROOT / "src"))
    from cursor_context_kit import config, indexer, rerank, retrieve, stats  # noqa: E402

    stats_before = stats.corpus()
    counts = indexer.reindex()
    sys.stderr.write("reindex: " + " ".join(f"{k}={v}" for k, v in counts.items()) + "\n")
    queries = yaml.safe_load(QUERIES.read_text(encoding="utf-8"))
    lines = ["# Context index eval", ""]
    ranks: list[int | None] = []
    timings: list[float] = []
    required = 0
    passed = 0
    gaps: list[str] = []
    for item in queries:
        repo = item.get("repo") or ""
        lex = item.get("lex") or ""
        vec = item.get("vec") or ""
        max_rank = int(item.get("max_rank", DEFAULT_MAX_RANK))
        known_gap = bool(item.get("known_gap", False))
        started = time.perf_counter()
        hits = retrieve._ranked(item["task"], repo, lex, vec)
        timings.append(time.perf_counter() - started)
        blocks = retrieve._blocks(hits)
        rank = _rank(item, blocks)
        rejected = item.get("reject_file")
        reject_clear = not rejected or not any(
            file_name == rejected for _s, file_name, _h, _b in blocks[:max_rank]
        )
        text = retrieve.get_context(item["task"], repo or None, BUDGET, lex, vec)
        tokens = indexer.token_count(text)
        ok = rank is not None and rank <= max_rank and reject_clear and tokens <= BUDGET + 50
        ranks.append(rank)
        rank_text = rank if rank is not None else "none"
        if known_gap:
            gaps.append(item["id"])
            status = "GAP-CLOSED" if ok else "GAP"
        else:
            required += 1
            passed += int(ok)
            status = "PASS" if ok else "FAIL"
        lines.append(
            f"- {item['id']}: {status} rank={rank_text} max_rank={max_rank} "
            f"reject_clear={reject_clear} tokens={tokens}"
        )
    total = len(queries)
    top1 = sum(1 for rank in ranks if rank == 1)
    top3 = sum(1 for rank in ranks if rank is not None and rank <= 3)
    mrr = sum(1 / rank for rank in ranks if rank) / total
    cold = timings[0] if timings else 0.0
    warm = sorted(timings[1:]) or [0.0]
    warm_mean = sum(warm) / len(warm)
    warm_p95 = warm[min(len(warm) - 1, math.ceil(0.95 * len(warm)) - 1)]
    reranker = f"on, {rerank.model_name()}, mode {rerank.mode()}" if rerank.enabled() else "off"
    lines.extend(
        [
            "",
            f"Passed {passed} of {required} required queries (every one must pass).",
            f"Known gaps, reported and not counted: {len(gaps)} ({', '.join(gaps)}).",
            f"Top-1: {top1} of {total}. Top-3: {top3} of {total}. Mean reciprocal rank: {mrr:.3f}.",
            f"Ranking time: first query {cold:.2f}s (cold, includes model load), warm mean {warm_mean:.2f}s, warm p95 {warm_p95:.2f}s.",
            f"Reranker: {reranker}.",
            f"Recency: {retrieve.recency_setting()}.",
            f"Corpus: {stats_before['files']} playbooks, {stats_before['tokens']} tokens.",
            f"Index: temporary, context folder {config.context_dir()}.",
        ]
    )
    report = "\n".join(lines) + "\n"
    REPORT.write_text(report, encoding="utf-8")
    sys.stdout.write(report)
    return 0 if passed == required else 1


if __name__ == "__main__":
    raise SystemExit(main())
