# FAQ

## Does it send my code or playbooks to a server?

No. Indexing, embedding and search run on your machine. The only network use is the
one-time download of the embedding model and tokenizer at install (and `ctx fetch-model`).

## Does it need an API key or an account?

No.

## Does it need an MCP server, Docker or a background service?

No. It is a command (`ctx`) that Cursor runs when you type `/ctx-context`. Nothing listens on a
port.

## Why not a local MCP server?

Many companies block local MCP servers. A command the agent runs is easier to allow, and it
has no server to host.

## Does it work on Windows?

Not natively. Use WSL and run the installer inside it. The installer targets macOS and
Linux.

## Do I have to write playbooks before I can use it?

No. Do your first task on a project as usual. When you decide it is fully done (testing is
optional), type `/ctx-context Capture context` in that chat. The agent writes what the task
taught into the playbook for that repo, creating it if needed. From the next related task on,
start a new chat on a cheap model and run `/ctx-context <task> --repo <repo>`.

## How does it decide which model to recommend?

After a fetch, the skill judges the task against three tiers. Cheap is for a small, clear
change that the playbook already explains. Mid is for several files or some ambiguity. Top is
for unclear design, cross-system work, hard debugging, or production and security risk. If
the playbooks had nothing useful, it steps up one tier. It is advice. You switch the model
yourself.

## Where are my playbooks kept?

In the folder you choose during install (default `~/cursor-context`). The uninstaller never
deletes that folder.

## Does Cursor read my playbooks automatically?

No, not by default. Cursor loads only the always-on core rule, and the agent searches the
playbooks when you run `/ctx-context`. The installer can also link playbooks into Cursor's
rules folder (`--auto-attach`), but only playbooks with a `globs` line attach to matching
files.

## Why does the search sometimes return the wrong section?

Usually the playbook heading does not use the words the task uses. Put the words a developer
would type in the heading or first line. Add `--lex` terms (exact names, error words, ticket
keys) or `--vec` (one sentence in the playbook's wording) to the skill call. See
[how-it-works.md](how-it-works.md).

## When do my files become searchable?

Enter a folder at installation to index its existing text files. Press Return, or pass
`--skip-index`, to defer this step. After a manual edit or a deferred install, run
`ctx reindex` and `ctx map`. A query searches the saved index. Capture refreshes it
after writing a new section.

## How big a corpus can it handle?

Each section is embedded once and only re-embedded when it changes. Query time depends on the
token budget, not on corpus size. The sample eval is small (eight playbooks), so test your own
corpus before relying on it.

## Is the benchmark proof it works for my team?

No. The eval checks the retrieval path with a fictional sample and queries written for it. Run
the eval on your own playbooks and add the tasks your team does.

## How do I change the token budget?

`ctx query '<task>' --budget 6000`. The skill uses the default of 4,000 unless you change it.

## Can I turn on a reranker?

Yes, with `CTX_RERANK=1`, after `scripts/fetch-models.sh`. It is off by default because it is a
larger download and adds time per query.

## How do I check the install?

Run `~/.cursor/context-index/ctx doctor`. It reports what needs fixing.

## How do I remove it?

Run `./uninstall.sh`. Add `--purge` to delete the index, model and Python environment too.
