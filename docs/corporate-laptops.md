# Installing on a corporate laptop

cursor-context-kit is a normal command-line tool. It needs no server, no admin rights, and
no container runtime. Most install problems on a managed laptop come from three things:
TLS inspection, a package proxy, and a blocked model download. This page covers each.

## Before you start

- macOS or Linux. On Windows, use WSL.
- The lock targets Python 3.12 with SQLite FTS5 and loadable extensions. The installer
  checks the existing kit environment and local Python installations. It can provision
  Python through uv or Homebrew on macOS. On Apple Silicon, `brew install python@3.12`
  provides an interpreter the installer recognizes.
- Write access to your home folder (`~/.cursor`). No admin rights are needed.

## Step 1: run the installer

```sh
./install.sh
```

It asks where to keep your context files. Pick a folder you control, such as
`~/cursor-context`. Put it in a backed-up location if your team shares playbooks through
a repo.

## TLS inspection (the most common problem)

Corporate proxies re-sign HTTPS traffic with a company certificate. Tools that carry
their own certificate list (such as Python's default trust store) then fail with an error
like `UnknownIssuer` or `certificate verify failed`.

- The installer sets `UV_SYSTEM_CERTS=1`, so uv uses the operating system's trust store,
  which already contains the company certificate.
- If the model download still fails on macOS, the installer offers to export the
  certificates macOS trusts to `~/.cursor/context-index/certs.pem` and retry. Answer yes.
  The file is created with owner-only permissions.
- On Linux, if the download fails, point the tools at your company CA bundle and rerun:

  ```sh
  export SSL_CERT_FILE=/path/to/company-ca-bundle.pem
  export REQUESTS_CA_BUNDLE=/path/to/company-ca-bundle.pem
  ./install.sh
  ```

## Package proxy or artifact mirror

If your company routes PyPI through an approved mirror, set the index for uv or pip before
running the installer:

```sh
export UV_INDEX_URL=https://your-mirror.example.com/simple
```

The dependencies are pinned in `requirements.lock` with hashes. The installer refuses a
package whose hash does not match, so a mirror cannot swap in different code silently.

## Blocked model download

The search model is downloaded once from Hugging Face and then used offline. If your
laptop cannot reach Hugging Face:

1. On a machine that can reach it, run `./install.sh` once, or
   `~/.cursor/context-index/ctx fetch-model`.
2. Copy the `~/.cursor/context-index/models` folder to the same path on the laptop.
3. Rerun `./install.sh`. It finds the cached model and skips the download.

Share the copied folder through an approved route only.

## What the installer changes

Everything it writes is listed in `~/.cursor/context-index/manifest.tsv`:

- `~/.cursor/context-index/`: the launcher, config, index, model and Python environment.
- `~/.cursor/skills/ctx-context/`: the skill.
- `~/.cursor/rules/`: the core rule, optional workflow rules, and the generated playbook map.

If a file already existed, the installer moves it to `<name>.cck-backup` and records it. It
never writes through a symlink to an existing kit or another folder. `./uninstall.sh`
reverses every change.

## Cursor settings

After the install, add the launcher to Cursor's Auto-Run allowlist:
`~/.cursor/context-index/ctx`. Otherwise Cursor asks for approval each time the skill runs
a search.

## Checking the install

```sh
~/.cursor/context-index/ctx doctor
```

It checks the model, the index, the config, the rules and the playbook map, and tells you
what to fix.

## Removing it

```sh
./uninstall.sh --purge
```

Your playbook folder is never deleted by the uninstaller.
