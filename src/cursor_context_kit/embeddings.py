"""Local embeddings. The query side carries the model prefix; documents do not.

Queries run fully offline from the persistent cache. Only fetch_model(), called by the
installer, allows the network.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from . import config

# Run fully offline from the persistent cache. Set before fastembed or tiktoken load.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

MODEL_NAME = "BAAI/bge-small-en-v1.5"
TOKENIZER_NAME = "cl100k_base"
DIMENSIONS = 384
BATCH_SIZE = 4
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_lock = threading.RLock()
_model = None


def models_dir() -> Path:
    return config.models_dir()


def _cache_env() -> None:
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(models_dir() / "tiktoken"))


_cache_env()


def model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding

                _model = TextEmbedding(
                    model_name=MODEL_NAME, cache_dir=str(models_dir() / "fastembed"),
                    threads=2, local_files_only=True,
                )
    return _model


def embed_documents(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    with _lock:
        vectors = list(model().embed(texts, batch_size=BATCH_SIZE))
    return [vector.tolist() for vector in vectors]


def embed_query(text: str) -> list[float]:
    return embed_documents([QUERY_PREFIX + text])[0]


def fetch_model() -> None:
    """Download the embedding model and the tokenizer into the cache. Installer only.

    Lifts the offline flags for this process. Every other code path stays offline.
    """
    os.environ["HF_HUB_OFFLINE"] = "0"
    _cache_env()
    import tiktoken
    from fastembed import TextEmbedding

    TextEmbedding(model_name=MODEL_NAME, cache_dir=str(models_dir() / "fastembed"))
    tiktoken.get_encoding(TOKENIZER_NAME)
