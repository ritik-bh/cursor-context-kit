"""Optional cross-encoder reranker. Off unless CTX_RERANK=1 or config.toml sets rerank = 1.

Mirrors embeddings.py: a lazy, thread-locked model from fastembed, cached under the
same models directory, and offline once the model is downloaded (see the installer).
"""

from __future__ import annotations

import threading

from . import config
from .embeddings import models_dir  # importing embeddings also sets the offline env vars

MODES = ("rrf", "rerank")

_lock = threading.RLock()
_encoder = None
_encoder_name = None


def enabled() -> bool:
    return config.rerank_on()


def model_name() -> str:
    return config.rerank_model()


def mode() -> str:
    value = config.rerank_mode()
    if value not in MODES:
        raise ValueError(f"rerank mode must be one of {MODES}, got {value!r}")
    return value


def _encoder_for(name: str):
    global _encoder, _encoder_name
    with _lock:
        if _encoder is None or _encoder_name != name:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            try:
                _encoder = TextCrossEncoder(model_name=name, cache_dir=str(models_dir() / "fastembed"))
            except Exception as error:
                raise RuntimeError(
                    f"reranker model {name} could not be loaded from the offline cache. "
                    "Run scripts/fetch-models.sh with network, or set CTX_RERANK=0."
                ) from error
            _encoder_name = name
    return _encoder


def scores(query: str, documents: list[str]) -> list[float]:
    encoder = _encoder_for(model_name())
    with _lock:
        return [float(score) for score in encoder.rerank(query, documents, batch_size=16)]
