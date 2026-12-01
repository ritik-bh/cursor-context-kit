"""Where the kit reads and writes.

Precedence for every setting: environment variable, then config.toml in CTX_HOME, then the default.
Read on every call, so tests and the eval can point at a temporary folder.
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path

DEFAULT_TICKET_PATTERN = r"[A-Z][A-Z0-9]+-\d+"


def ctx_home() -> Path:
    """Index, model, virtualenv, launcher and config. Rebuilt per machine, so never in git."""
    return Path(os.environ.get("CTX_HOME", Path.home() / ".cursor" / "context-index"))


def _file_settings() -> dict:
    path = ctx_home() / "config.toml"
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _setting(key: str, env: str, default: str) -> str:
    value = os.environ.get(env)
    if value not in (None, ""):
        return value
    stored = _file_settings().get(key)
    if stored not in (None, ""):
        return str(stored)
    return default


def context_dir() -> Path:
    """The folder of playbooks the user keeps. Indexed by ctx query."""
    return Path(_setting("context_dir", "CTX_CONTEXT_DIR", str(Path.home() / "cursor-context"))).expanduser()


def cursor_rules_dir() -> Path:
    """Where Cursor loads always-on rules from. The generated map is written here."""
    return Path(_setting("cursor_rules_dir", "CTX_RULES", str(Path.home() / ".cursor" / "rules"))).expanduser()


def db_path() -> Path:
    return Path(_setting("index_db", "CTX_INDEX_DB", str(ctx_home() / "data" / "index.db"))).expanduser()


def pending_path() -> Path:
    path = db_path()
    return path.with_name(path.name + ".pending")


def models_dir() -> Path:
    return ctx_home() / "models"


def map_path() -> Path:
    return cursor_rules_dir() / "context-map.mdc"


def ticket_pattern() -> str:
    value = _setting("ticket_pattern", "CTX_TICKET_PATTERN", DEFAULT_TICKET_PATTERN)
    try:
        re.compile(value)
    except re.error as error:
        raise ValueError(
            f"ticket_pattern {value!r} is not a valid regular expression ({error}). "
            "Fix it in config.toml or CTX_TICKET_PATTERN."
        ) from error
    return value


def tracker() -> str:
    return _setting("tracker", "CTX_TRACKER", "none")


def recency_on() -> bool:
    return _setting("recency", "CTX_RECENCY", "1") == "1"


def recency_max() -> float:
    return float(_setting("recency_max", "CTX_RECENCY_MAX", "0.15"))


def recency_half_life() -> float:
    return float(_setting("recency_half_life", "CTX_RECENCY_HALF_LIFE", "180"))


def rerank_on() -> bool:
    return _setting("rerank", "CTX_RERANK", "0") == "1"


def rerank_model() -> str:
    return _setting("rerank_model", "CTX_RERANK_MODEL", "BAAI/bge-reranker-base")


def rerank_mode() -> str:
    return _setting("rerank_mode", "CTX_RERANK_MODE", "rrf")
