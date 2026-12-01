"""Shared fixtures. Every test runs against temporary folders, never the user's ~/.cursor.

Embedding tests need the model. They look for a model cache in CCK_MODELS, then in
~/.cursor/context-index/models, and skip when neither exists. CI fetches the model first.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_MODEL_SOURCES = [
    Path(os.environ["CCK_MODELS"]) if os.environ.get("CCK_MODELS") else None,
    Path.home() / ".cursor" / "context-index" / "models",
]


def _model_source() -> Path | None:
    for candidate in _MODEL_SOURCES:
        if candidate and (candidate / "fastembed").is_dir():
            return candidate
    return None


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An isolated CTX_HOME, rules folder, and context folder. Also clears any real ctx settings."""
    ctx_home = tmp_path / "ctx-home"
    ctx_home.mkdir()
    rules = tmp_path / "rules"
    rules.mkdir()
    context = tmp_path / "context"
    context.mkdir()
    for name in [
        "CTX_HOME", "CTX_CONTEXT_DIR", "CTX_RULES", "CTX_INDEX_DB", "CTX_CWD", "CTX_TICKET_PATTERN",
        "CTX_TRACKER", "CTX_RECENCY", "CTX_RECENCY_MAX", "CTX_RECENCY_HALF_LIFE", "CTX_RERANK",
        "CTX_RERANK_MODEL", "CTX_RERANK_MODE",
    ]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CTX_HOME", str(ctx_home))
    monkeypatch.setenv("CTX_RULES", str(rules))
    monkeypatch.setenv("CTX_CONTEXT_DIR", str(context))
    monkeypatch.setenv("CTX_INDEX_DB", str(ctx_home / "index.db"))
    return {"ctx_home": ctx_home, "rules": rules, "context": context}


@pytest.fixture
def model_home(home):
    """Like home, plus a model cache linked in. Skips when no model is available."""
    source = _model_source()
    if source is None:
        pytest.skip("no embedding model cache: set CCK_MODELS or run ctx fetch-model")
    (home["ctx_home"] / "models").symlink_to(source, target_is_directory=True)
    return home
