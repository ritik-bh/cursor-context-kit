# Contributing

Thanks for helping. Keep changes small and focused, and keep the project free of employer,
customer or personal data.

## Set up

```sh
python3.12 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.lock
.venv/bin/pip install --no-deps -e . "pytest>=8" "pyyaml==6.0.3"
```

Fetch the embedding model once for tests that need it:

```sh
CTX_HOME=$PWD/.ctx-home .venv/bin/ctx fetch-model
export CCK_MODELS=$PWD/.ctx-home/models
```

## Before you open a pull request

```sh
.venv/bin/python -m pytest -q                 # unit tests
.venv/bin/python eval/run_eval.py             # retrieval eval, must pass every required query
sh tests/install_test.sh                      # installer and uninstaller in a temporary HOME
shellcheck install.sh uninstall.sh tests/install_test.sh scripts/fetch-models.sh
```

Tests never touch your real `~/.cursor`. Keep it that way: use the temporary folders the
fixtures provide.

## Changing dependencies

Edit `pyproject.toml`, then regenerate `requirements.lock` with hashes, and commit both. The
installer installs only the locked versions.

## Style

- Python: small functions, standard library first, type hints where they help.
- Shell: POSIX `sh`, passes `shellcheck` with no warnings.
- Docs: plain sentences, no marketing claims that the eval does not back.

## Data rules

- Use fictional names in examples and tests (the `acme-*` sample is the model).
- Never commit real playbooks, tokens, account ids, hostnames or internal project names.
- Check your diff before you push.

## Commits and pull requests

Describe the change in one line and say why it is needed. A pull request that changes search
behaviour should include the eval output before and after.
