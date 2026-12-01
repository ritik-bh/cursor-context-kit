# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private vulnerability
reporting on this repository (Security tab, then "Report a vulnerability"). Include the version,
and the steps to reproduce.

## What the project does with your data

- Indexing, embedding and search run locally. Playbook text is not sent to a hosted service.
- The installer downloads the embedding model and tokenizer once, from their official hosts,
  and installs dependencies pinned with hashes from `requirements.lock`.
- The installer writes under `~/.cursor` and your chosen context folder. If it has to install
  uv, it also writes `~/.local/bin/uv`. It records every change in a manifest so it can be
  undone.
- The installer never writes through a symlink into another folder (for example an existing
  copy of this kit), and it backs up any file it replaces.

## Guidance for users

- Keep secrets, tokens, account ids and personal data out of playbooks. Search results are
  printed into the agent's chat, so anything in a playbook can reach the model.
- Review each playbook before you share it with a team or a public repo.
- Add the launcher to Cursor's Auto-Run allowlist deliberately, and only for this command.
