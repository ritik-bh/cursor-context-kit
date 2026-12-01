"""Check the install and say what to fix. Read-only: it changes nothing."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from . import config, contextmap, indexer, sources


def _line(status: str, name: str, detail: str) -> str:
    return f"[{status:4}] {name}: {detail}"


def run() -> int:
    rows: list[str] = []
    failed = False

    version = sys.version_info
    ok = version[:2] == (3, 12)
    failed |= not ok
    rows.append(_line("OK" if ok else "FAIL", "python", f"{version.major}.{version.minor} (locked installer uses 3.12)"))

    try:
        import sqlite_vec

        db = sqlite3.connect(":memory:")
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        vec_version = db.execute("select vec_version()").fetchone()[0]
        rows.append(_line("OK", "sqlite extensions", f"sqlite-vec {vec_version} loads"))
    except Exception as error:  # noqa: BLE001 - report any failure as a fix hint
        failed = True
        rows.append(_line("FAIL", "sqlite extensions", f"{error}. Use a Python built with extension loading, such as one from uv."))

    cache = config.models_dir() / "fastembed"
    if cache.is_dir() and any(cache.iterdir()):
        rows.append(_line("OK", "embedding model", f"cached in {cache}"))
    else:
        failed = True
        rows.append(_line("FAIL", "embedding model", "not cached. Run ctx fetch-model with network, or rerun install.sh."))

    try:
        indexer.token_count("check")
        rows.append(_line("OK", "tokenizer", "cached and loads offline"))
    except Exception as error:  # noqa: BLE001
        failed = True
        rows.append(_line("FAIL", "tokenizer", f"{error}. Run ctx fetch-model with network."))

    context = config.context_dir()
    deferred = config.pending_path().exists()
    if deferred:
        rows.append(_line("NOTE", "context folder", f"{context} (index pending, run ctx reindex and ctx map)"))
    elif context.is_dir():
        count = sum(path.is_relative_to(context) for _, path, _ in sources.documents())
        rows.append(_line("OK", "context folder", f"{context} ({count} playbooks)"))
    else:
        rows.append(_line("WARN", "context folder", f"{context} is missing. Create it or set context_dir in config.toml."))

    map_file = config.map_path()
    if deferred:
        rows.append(_line("NOTE", "playbook map", "pending initial indexing"))
    elif map_file.exists() and map_file.read_text(encoding="utf-8") == contextmap.build():
        rows.append(_line("OK", "playbook map", f"current at {map_file}"))
    else:
        rows.append(_line("WARN", "playbook map", "missing or out of date. Run ctx map."))

    index_file = config.db_path()
    rows.append(
        _line("OK", "search index", f"{index_file}")
        if index_file.exists() and not deferred
        else _line("WARN", "search index", "not built yet. Run ctx reindex.")
    )

    skill = Path.home() / ".cursor" / "skills" / "ctx-context" / "SKILL.md"
    rows.append(
        _line("OK", "ctx-context skill", f"installed at {skill.parent}")
        if skill.exists()
        else _line("WARN", "ctx-context skill", "not found. Rerun install.sh to install it into ~/.cursor/skills.")
    )

    rows.append(_line("NOTE", "Cursor Auto-Run", "add the ctx path to the allowlist: Settings, Agents, Auto-Run"))

    print("\n".join(rows))
    print("result: " + ("problems found, see FAIL lines" if failed else "ready"))
    return 1 if failed else 0
