---
name: ctx-context
description: Fetches task-specific playbook sections from the local context index and recommends a model for the task, or saves what a finished task taught when the text is "Capture context". Use only when the user explicitly invokes /ctx-context.
disable-model-invocation: true
---

# ctx-context

This skill has two modes. If the text after the skill name is `Capture context` (any letter case, optionally followed by `--repo <name>`), follow **Capture**. Otherwise follow **Fetch**.

The workflow it supports:

1. **First task on a project.** The developer works as usual. No playbook is needed yet.
2. **Task done.** When the developer decides the task is fully complete (testing is optional), they run `/ctx-context Capture context` in the same chat. The lessons go into that project's playbook.
3. **Every related task after that.** The developer starts a new chat on a cheap model, runs `/ctx-context <task> --repo <repo>`, gets the playbook sections and a recommended model, and switches to that model for the work.

For every command below: run it as a standalone command, single-quote every argument, keep `'`, `$`, backticks, `;`, `|` and `&` out of the text, and never chain it with other commands. If the command is not on the Auto-Run allowlist, run it with full permissions.

## Fetch

The search runs on the user's machine with no model calls, so a cheap model can run this mode.

1. **Task.** Use the text after the skill name. If nothing follows, write a one-sentence summary of the current request.
2. **Repo.** Use `--repo <name>` if the user named one. Otherwise open the playbook map, `context-map.mdc` in the Cursor rules folder, and choose the repo whose playbooks match the task. Use only a repo name that appears in the map. If nothing matches, leave `--repo` out. Do not guess a repo from the workspace folder name.
3. **Run the query.**

   ```sh
   __CTX_LAUNCHER__ query '<task>' --repo <repo> [--lex '<terms>'] [--vec '<sentence>']
   ```

   `--lex` is optional. Use it for exact terms the playbook probably contains: repo names, tool names, error words, or ticket keys. `--vec` is optional. Use it for one sentence in the playbook's own wording. Add them when the task is vague or uses different words from the playbooks. Leave them out for a precise task.
4. **Retry once if off-topic.** If none of the returned headings relate to the task, run one more query. Add `--lex` with exact terms and `--vec` with one sentence in the playbook's wording. Stop after two queries in total, and say which sections you could not find.
5. **Newest fetch wins.** The output of this invocation replaces any earlier fetch in this chat. To read a cited section in full, run `__CTX_LAUNCHER__ section '<cited relative path>' '<heading>'` within the same invocation only.
6. **Recommend a model.** Judge the work the task needs, using the fetched sections, and pick the cheapest tier that can do it well:

   | Tier | Pick it when the task is | Examples |
   |---|---|---|
   | Cheap (Composer, Haiku-class, Gemini Flash-class) | A small, clear change in one place, and the fetched sections already say how | Rename, small fix, a test, docs, config tweak |
   | Mid (Sonnet-class, Gemini Pro-class) | Several files, or some ambiguity that needs code reading to settle | A feature across a few files, an implementation plan |
   | Top (Opus-class) | Unclear design, cross-system contracts, hard debugging, or production or security risk | A new service boundary, a race condition, an auth change |

   If the playbooks returned nothing useful for the task, step up one tier, because the model has to work it out from the code.
7. **Reply.** Write one `source:` line for each loaded section. Then write one line: `Recommended model for this task: <tier> (<examples>) - <one-line reason>`. Then tell the user they can switch to that model in this chat now. The fetched sections stay in the chat. Stop there, unless the same message also asked you to start the work.

## Capture

1. **Check the task is finished.** If this chat has no finished task, or the user says work is still going, say so and stop. Testing is optional.
2. **Repo.** Use `--repo <name>` if the user gave one. Otherwise use the git repository where this chat's changes were made: the name of its top folder. If the changes span several repositories, or it is unclear, ask which one.
3. **Find the playbook.** Run `__CTX_LAUNCHER__ doctor` and read the `context folder` line. The playbook is `<context folder>/<repo>.mdc`.
4. **Create it if missing.** Create the context folder if needed. Start the file with YAML front matter between `---` lines. Include `repo:` with the repo name, `alwaysApply: false`, and a one-sentence `description:`. Add a Markdown heading for the repository.
5. **Write what the task taught.** Add one heading per topic, named the way a developer would search for it. Cover:
   - what the task was, and the approach that worked;
   - the files, commands, and settings that mattered;
   - pitfalls hit, and how they were solved;
   - review findings that were fixed, each with the fix;
   - test results with the date and the numbers, if tests were run.

   Write rules as instructions ("Do X", "Never Y"), 150 to 400 words per heading. If an existing section is now wrong, update it, add the date to its heading, or mark the old heading `superseded` (search ranks superseded sections lower). Leave out secrets, tokens, account ids, personal data, whole diffs, and raw logs.
6. **Index and check.** Run `__CTX_LAUNCHER__ reindex`, then `__CTX_LAUNCHER__ map`, then `__CTX_LAUNCHER__ query '<a task the new section should answer>' --repo <repo>`. Confirm the new section is cited. If `map` reports the size limit, there are too many playbooks to list: tell the user, and suggest merging small playbooks for the same repo.
7. **Reply.** Give the playbook path, the headings added or changed, and whether the check query cited them. End with: `For the next task on <repo>, start a new chat on a cheap model and run /ctx-context <task> --repo <repo>.` Do not commit the playbook unless the user asked. The context folder may be a repository the team shares.

## Examples

```
/ctx-context add a retry for card timeouts --repo acme-api
```

Runs `query 'add a retry for card timeouts' --repo acme-api`, lists the cited `source:` lines, recommends a model, and stops so the user can switch.

```
/ctx-context how urgent is a checkout outage --lex 'severity SEV1 checkout' --vec 'classify how urgent a production problem is'
```

Runs `query` with the task and the two optional terms. There is no `--repo`, so the search is not biased to one repo.

```
/ctx-context Capture context
```

Saves what this chat's finished task taught into the repo's playbook, reindexes, and checks that the new section is found.
