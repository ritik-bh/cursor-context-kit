# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0]

First public release.

- Hybrid search over playbook sections: SQLite FTS5 (BM25) plus `sqlite-vec` embeddings
  (`BAAI/bge-small-en-v1.5`), fused with reciprocal rank fusion.
- Repo boost, superseded and historical down-weighting, and an optional recency term.
- Token-budgeted output with `source:` citations and numbered repeated headings.
- `ctx` commands: `reindex`, `query`, `section`, `map`, `doctor`, `stats`, `fetch-model`.
- Generated playbook map kept under 700 tokens.
- `ctx-context` skill with two modes: fetch (sections plus a recommended model tier) and
  `Capture context` (writes a finished task's lessons into the repo's playbook).
- Core always-on rule, and an opt-in workflow pack (ticket workflow, git safety, context
  capture, model guide).
- Interactive macOS and Linux installer with a manifest, backups, and a symlink guard;
  `uninstall.sh` reverses it, with `--purge` for the index.
- Hash-locked dependencies (`requirements.lock`).
- Fictional sample corpus and a 21-query retrieval eval.
- Unit tests, an installer test run in a temporary HOME, and CI with shellcheck and secret
  scanning.
