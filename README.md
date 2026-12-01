# cursor-context-kit

Local context search for Cursor rules, runbooks, and agent skills. Give Cursor a task and
the kit retrieves relevant passages from your files, each with its filename and section
heading. The default response budget is 4,000 tokens.

For example, ask how to retry a card payment after a timeout. A keyword search can find the
processor name, while vector search can find the retry policy even if your question uses
different words. The bundled example points Cursor to this section:

```text
source: acme-api.mdc#acme-api playbook > Payments retry policy
```

The kit runs as a Python CLI with a local SQLite index. Search needs no API key, Docker
container, or MCP server.

## Install on macOS or Linux

```sh
git clone https://github.com/ritik-bh/cursor-context-kit.git
cd cursor-context-kit
./install.sh
```

Choose a folder of existing context files to index during installation, or press Return to
skip. The installer checks for Python 3.12 with SQLite extension support, installs the
locked dependencies, and downloads the embedding model and tokenizer. Later searches use
the local model cache. Windows users can run the installer inside WSL.

Restart Cursor to load the skill and rules. To allow Cursor to run searches without a prompt
each time, add `~/.cursor/context-index/ctx` to its Auto-Run allowlist.

### Try the bundled playbooks

For a first install with fictional sample data, run this **in place of** the interactive
installer above, from the cloned repository:

```sh
./install.sh --yes --no-workflow --context-dir "$PWD/examples/context"
"$HOME/.cursor/context-index/ctx" query "How should we retry a card processor timeout?" --repo acme-api
```

Look for the **Payments retry policy** heading. Open the sample to compare the citation
with the original instructions. [Example payment playbook](examples/context/acme-api.mdc)

To use your own files, rerun the installer with your context directory:

```sh
./install.sh --yes --no-workflow --context-dir "$HOME/cursor-context"
```

## Use the Cursor agent skill

| When | What to type in Cursor | What it does |
|---|---|---|
| Starting a related task | `/ctx-context add a retry for card timeouts --repo acme-api` | Fetches cited sections and recommends a model tier for the work. |
| Finishing a task worth remembering | `/ctx-context Capture context` | Writes the lessons to a repository playbook, updates the index and map, and checks that the new section is searchable. |

Replace `acme-api` with your repository name. You can also omit `--repo`. A smaller
model can run the fetch, and you can switch models in the same chat once you know what the
work involves. [Model selection guide](docs/model-guide.md)

## How local search works

1. **Read context files.** The indexer scans nested folders for Markdown, Cursor
   `.mdc` rules, plain text, JSONL, YAML, and other supported text files. Markdown
   headings split playbooks into sections. Files without headings are chunked as documents.
2. **Build the index.** FastEmbed generates embeddings locally. SQLite stores the chunks,
   an FTS5 keyword index, and vectors through `sqlite-vec`. Reindexing reuses unchanged
   chunks and saves progress after each file.
3. **Retrieve sections.** A query combines BM25 keyword search and vector search using
   reciprocal rank fusion. A repository name boosts that repository's matches. The CLI
   returns cited sections within the requested token budget.

After editing a context file by hand, refresh the index and the playbook map:

```sh
"$HOME/.cursor/context-index/ctx" reindex
"$HOME/.cursor/context-index/ctx" map
```

Capture runs both commands automatically. For a deferred install, use `./install.sh --skip-index`
and set `context_dir` in the config before the first manual reindex. [Indexing and ranking details](docs/how-it-works.md)

## Installation and diagnostics

| Component | Default location |
|---|---|
| CLI, model cache, configuration, and search index | `~/.cursor/context-index/` |
| Cursor agent skill | `~/.cursor/skills/ctx-context/` |
| Core rule and generated playbook map | `~/.cursor/rules/` |
| Your playbooks | Folder chosen during installation, or `~/cursor-context` for later capture |

The optional workflow rules cover ticket handling, Git safety, context capture, and model
selection. Use `--no-workflow` to skip them. Run `./install.sh --help` for all options.

```sh
"$HOME/.cursor/context-index/ctx" doctor
"$HOME/.cursor/context-index/ctx" stats
```

If a model download fails on a managed network, see the [corporate laptop installation guide](docs/corporate-laptops.md).

## Configuration

Settings live in `~/.cursor/context-index/config.toml`. An environment variable with the
same meaning overrides the file.

| Setting | Environment variable | Default |
|---|---|---|
| `context_dir` | `CTX_CONTEXT_DIR` | `~/cursor-context` (installer asks) |
| `cursor_rules_dir` | `CTX_RULES` | `~/.cursor/rules` |
| `index_db` | `CTX_INDEX_DB` | `~/.cursor/context-index/data/index.db` |
| `ticket_pattern` | `CTX_TICKET_PATTERN` | `[A-Z][A-Z0-9]+-\d+` |
| `tracker` | `CTX_TRACKER` | `none` |
| `recency` | `CTX_RECENCY` | `1` (on) |
| `recency_max` | `CTX_RECENCY_MAX` | `0.15` |
| `recency_half_life` | `CTX_RECENCY_HALF_LIFE` | `180` days |
| `rerank` | `CTX_RERANK` | `0` (off) |
| `rerank_model` | `CTX_RERANK_MODEL` | `BAAI/bge-reranker-base` |
| `rerank_mode` | `CTX_RERANK_MODE` | `rrf` |

Reranking is optional and off by default. Turn it on only after running
`scripts/fetch-models.sh`, because the reranker is a larger download.

## Retrieval evaluation

The bundled evaluation contains eight fictional playbooks and 21 hand-written queries.
In a local run, the expected section ranked first for all 21. The examples and queries
were designed together. To measure retrieval quality for your team, test questions drawn
from your own work. [Evaluation queries](eval/queries.yaml) · [Evaluation runner](eval/run_eval.py)

## Privacy

Indexing, embedding, and CLI search run locally. When you use `/ctx-context`, the
retrieved passages become part of your Cursor chat and are available to the model handling
that chat. Choose context files accordingly. [Security policy](SECURITY.md)

## Uninstall

From the cloned repository, run `./uninstall.sh` to remove the installed launcher, skill,
and rules. Run `./uninstall.sh --purge` to also delete the kit's index, downloaded models,
and Python environment. Your separate context folder is preserved.

## Contributing and license

Issues and pull requests are welcome. The project is available under the MIT License.
[Contributor guide](CONTRIBUTING.md) · [FAQ](docs/faq.md) · [License](LICENSE)
