# How it works

## The problem

An agent working on a task needs the team's rules for that task: how to add a retry, how to
name a branch, how to handle an incident. If every rule file is loaded into every chat, the
agent pays for thousands of tokens it does not need, on every turn. If nothing is loaded,
the agent guesses.

cursor-context-kit gives the agent a cheap, local search. It returns only the sections
that match the task, packed into a fixed budget, with a citation.

## Components

- **Context files.** The selected folder is scanned recursively for UTF-8 text and
  BOM-marked UTF-16/32 text. Markdown headings supply section names. Plain text gets
  a Document section. Citations use relative paths so two subfolders can both have a
  `notes.txt`. Cursor's separate rules folder still supplies top-level `.mdc` files.
  Hidden entries, common backup files, binary files and directory symlinks are skipped.
- **Indexer** (`indexer.py`). Reads playbooks and workflow rules, splits them by heading
  outside code fences, and stores each section in SQLite. It embeds only sections that
  changed since the last run.
- **Search** (`retrieve.py`). Runs two searches and merges them:
  - keyword search with SQLite FTS5 (BM25), for exact names such as `PROJ-123`, tool names
    and error words;
  - vector search with `sqlite-vec` and the local `BAAI/bge-small-en-v1.5` model, for
    meaning when the words differ.
  The two ranked lists are fused with reciprocal rank fusion (k = 60).
- **Ranking adjustments.** A section from the named repo gets a boost (1.75); a section from
  another repo is down-weighted (0.25). A section whose heading or nearby text says
  `superseded` or `historical` is down-weighted (0.35). A recency term, on by default and
  capped at 0.15 with a 180-day half-life, favours newer dated headings.
- **Packing.** Sections are returned in rank order until the token budget (default 4,000,
  counted with tiktoken `cl100k_base`) is full. Repeated headings in one file are numbered,
  such as `Title (2)`, so each one can be cited.
- **Playbook map** (`contextmap.py`). A generated list of repos (from each playbook's
  `repo:` line) and their playbook file names, kept under 700 tokens. The agent reads it to pick a `--repo`.
- **Skill** (`skills/ctx-context/SKILL.md`). The `/ctx-context` command, with two modes:
  - **Fetch** runs `ctx query` once, retries once with better terms if the results are
    off-topic, reports the `source:` lines, and recommends a model tier for the task.
  - **Capture** (`/ctx-context Capture context`) runs after a finished task. It writes what
    the task taught into `<context folder>/<repo>.mdc`, then runs `ctx reindex` and `ctx map`
    and checks that a query finds the new section.
- **Core rule** (`rules/core/context-index.mdc`). Always applied. It tells the agent not to
  search on its own and to use only the latest fetch.

## Why the skill, not a rule, does the search

A rule that says "search before every task" is loaded and paid for on every turn. A skill
runs only when a user types `/ctx-context`. The core rule is short and stops the agent
searching by itself.

## Why a command, not an MCP server

A local MCP server is often blocked on managed laptops. A command the agent runs needs no
server, no open port, and no approval beyond Cursor's command allowlist.

## Offline by design

- The embedding model and the tokenizer are downloaded once, at install.
- Queries default to `HF_HUB_OFFLINE=1`, so they read only the local cache.
- Nothing is sent to a hosted service.

## Sizes and speed

On the bundled eight-playbook sample (about 2,000 tokens), a warm query takes about 0.01 s
and returns about 2,000 tokens. Larger corpora take longer to embed at reindex time, but the
query stays bounded by the token budget.

## Limits

- Search quality depends on how the playbooks are written. Use clear headings and one rule
  per bullet. See `templates/playbook.mdc`.
- Vector search needs the model. If the model is missing, `ctx doctor` says so.
- The reranker (`CTX_RERANK=1`) is optional and off. It needs one more download and adds a
  little time per query.
