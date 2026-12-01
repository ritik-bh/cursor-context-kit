#!/bin/sh
# Download reranker models into the context-index cache. Needs network once.
# Only needed for opt-in reranking (CTX_RERANK=1). Queries stay offline afterwards.
# Usage: scripts/fetch-models.sh [model ...]
set -eu
CTX_HOME="${CTX_HOME:-$HOME/.cursor/context-index}"
PY="$CTX_HOME/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "No Python environment at $CTX_HOME/.venv. Create it before fetching." >&2
  exit 1
fi
if [ "$#" -eq 0 ]; then
  set -- BAAI/bge-reranker-base  # the default CTX_RERANK_MODEL
fi
# HF_HUB_OFFLINE=0 applies to this one run only.
CTX_HOME="$CTX_HOME" HF_HUB_OFFLINE=0 "$PY" - "$@" <<'PY'
import os, sys
from pathlib import Path
from fastembed.rerank.cross_encoder import TextCrossEncoder

cache = str(Path(os.environ["CTX_HOME"]) / "models" / "fastembed")
for name in sys.argv[1:]:
    TextCrossEncoder(model_name=name, cache_dir=cache)
    print("cached", name)
PY
