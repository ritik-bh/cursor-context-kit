"""Discover text in the selected context directory and Cursor's top-level rules."""

from __future__ import annotations

import codecs
import os
import re
from collections.abc import Iterator
from pathlib import Path

from . import config

_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f]")
_BACKUP = re.compile(r"(?:~|\.(?:bak(?:-.*)?|pre-kit|cck-backup|swp))$", re.I)
_BINARY_SUFFIXES = {".pdf", ".zip", ".gz", ".docx", ".xlsx", ".pptx", ".db", ".sqlite"}
_STARTER = "# Your context folder\n\n"
_STARTER_LINES = ("Each .mdc file here is a playbook", "Keep text context files here.")


def read_text(path: Path) -> str | None:
    """Check a prefix before reading a whole binary. Accept UTF-8 and BOM-marked UTF-16/32."""
    if path.suffix.lower() in _BINARY_SUFFIXES:
        return None
    with path.open("rb") as stream:
        head = stream.read(8192)
        encoding = "utf-8-sig"
        if head.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            encoding = "utf-32"
        elif head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encoding = "utf-16"
        decoder = codecs.getincrementaldecoder(encoding)()
        try:
            prefix = decoder.decode(head)
            if _BINARY_CONTROL.search(prefix):
                return None
            rest = decoder.decode(stream.read(), final=True)
        except UnicodeDecodeError:
            return None
    if _BINARY_CONTROL.search(rest):
        return None
    return (prefix + rest).replace("\r\n", "\n").replace("\r", "\n")


def _raise_walk_error(error: OSError) -> None:
    raise error


def _paths() -> Iterator[tuple[str, Path]]:
    context = config.context_dir()
    if context.is_dir():
        root = context.resolve()
        for directory, dirs, names in os.walk(context, onerror=_raise_walk_error):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {"node_modules", "__pycache__"})
            for name in sorted(names):
                if name.startswith(".") or _BACKUP.search(name):
                    continue
                path = Path(directory) / name
                if path.is_file() and (not path.is_symlink() or path.resolve().is_relative_to(root)):
                    yield path.relative_to(context).as_posix(), path
    for path in sorted(config.cursor_rules_dir().glob("*.mdc")):
        if not path.name.startswith(".") and path.is_file():
            yield path.name, path


def documents() -> Iterator[tuple[str, Path, str]]:
    """Relative paths identify nested files. A context document wins over a same-name rule."""
    seen = {config.map_path().name}
    for name, path in _paths():
        if name in seen:
            continue
        text = read_text(path)
        if text is None:
            continue
        if name == "README.md" and any(text.startswith(_STARTER + line) for line in _STARTER_LINES):
            continue
        seen.add(name)
        yield name, path, text
