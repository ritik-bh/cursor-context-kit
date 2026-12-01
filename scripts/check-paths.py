"""Verify that removing kit state cannot also remove source files or the user home."""

import sys
import tomllib
from pathlib import Path

state = Path(sys.argv[1]).resolve()
home = Path.home().resolve()
project = Path(__file__).resolve().parents[1]
if any(path.is_relative_to(state) for path in (home / ".cursor", project)):
    sys.exit(f"Unsafe kit state directory: {state}")

if len(sys.argv) == 3:
    context = Path(sys.argv[2])
else:
    settings = state / "config.toml"
    if settings.exists():
        with settings.open("rb") as stream:
            context = Path(tomllib.load(stream).get("context_dir", home / "cursor-context"))
    else:
        context = home / "cursor-context"
context = context.expanduser().resolve()
if context.is_relative_to(state) or state.is_relative_to(context):
    sys.exit(f"Choose separate context and state folders. These paths overlap: {context} and {state}")
