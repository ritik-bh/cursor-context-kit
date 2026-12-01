"""Split rule files into heading-path chunks and reindex them incrementally."""

from __future__ import annotations

import fcntl
import functools
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import tiktoken

from . import config, embeddings, sources, store

MAX_CHUNK_TOKENS = 600
OVERLAP_TOKENS = 50



@functools.lru_cache(maxsize=1)
def _encoder():
    # Loaded on first use, so ctx doctor can report a missing tokenizer instead of crashing on import.
    return tiktoken.get_encoding("cl100k_base")
_HEADING = re.compile(r"^(#{1,3})[ \t]+(.+?)\s*$", re.MULTILINE)
_FENCE = re.compile(r"^[ \t]*(```|~~~)", re.MULTILINE)

GENERIC_GLOBS = {
    "function",
    "module",
    "docs",
    "src",
    "models",
    "external",
    "deployment",
    "schemas",
    "signals_framework",
    "tests",
    "resources",
    "scripts",
    "jobs",
    "dev_experience",
    "design",
    "alerts",
}

_STATUS_KEYS = (
    ("superseded", ("superseded",)),
    ("historical", ("historical",)),
    ("not-started", ("not started", "not-started")),
    ("local", ("local, not", "not pushed", "not deployed", "local working tree")),
    ("shipped", ("shipped", "merged")),
)


def token_count(text: str) -> int:
    return len(_encoder().encode_ordinary(text))


def _tail(text: str, count: int) -> str:
    ids = _encoder().encode_ordinary(text)
    if len(ids) <= count:
        return text
    return _encoder().decode(ids[-count:])


@dataclass
class Chunk:
    file: str
    section_path: str
    chunk_index: int
    text: str
    body: str
    repo: str
    tickets: str
    status: str
    always_apply: int
    mtime: float
    content_hash: str


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Read description, globs, and alwaysApply. Tolerates folded and comma globs."""
    if not text.startswith("---"):
        return {"description": "", "globs": "", "alwaysApply": False, "repo": ""}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {"description": "", "globs": "", "alwaysApply": False, "repo": ""}, text
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        return {"description": "", "globs": "", "alwaysApply": False, "repo": ""}, text
    raw_lines = lines[1:end]
    body = "\n".join(lines[end + 1 :])
    description: list[str] = []
    globs: list[str] = []
    always = False
    repo = ""
    mode = ""
    for line in raw_lines:
        indented = line.startswith((" ", "\t"))
        if mode and indented:
            (description if mode == "description" else globs).append(line.strip())
            continue
        mode = ""
        if line.startswith("description:"):
            value = line.split(":", 1)[1].strip()
            if value not in {">", ">-", "|", "|-"}:
                description.append(value.strip("\"'"))
            mode = "description"
        elif line.startswith("alwaysApply:"):
            always = "true" in line.split(":", 1)[1].lower()
        elif line.startswith("repo:"):
            repo = line.split(":", 1)[1].strip().strip("\"'")
        elif line.startswith("globs:"):
            globs.append(line.split(":", 1)[1].strip())
            mode = "globs"
    meta = {
        "description": " ".join(part for part in description if part).strip().strip("\"'"),
        "globs": " ".join(globs),
        "alwaysApply": always,
        "repo": repo,
    }
    return meta, body


def repo_for(globs: str, declared: str = "") -> str:
    # A repo: line in the playbook front matter wins. Otherwise infer it from a **/<name>/** glob.
    if declared:
        return declared
    names = re.findall(r"\*\*/([A-Za-z0-9_.-]+)/\*\*", globs)
    for name in names:
        if name not in GENERIC_GLOBS:
            return name
    return ""


def infer_status(heading: str, body: str) -> str:
    heading_l = heading.lower()
    window = body.lower()[:500]
    for label, keys in _STATUS_KEYS:
        if any(key in heading_l for key in keys):
            return label
    for label, keys in _STATUS_KEYS:
        if any(key in window for key in keys):
            return label
    return ""


def _in_fence(body: str, position: int) -> bool:
    return len(_FENCE.findall(body, 0, position)) % 2 == 1


def _sections(body: str) -> list[tuple[str, str]]:
    # A "# comment" line inside a code block is not a markdown heading.
    matches = [match for match in _HEADING.finditer(body) if not _in_fence(body, match.start())]
    if not matches:
        stripped = body.strip()
        return [("Document", stripped)] if stripped else []
    parts: list[tuple[str, str]] = []
    preamble = body[: matches[0].start()].strip()
    if preamble:
        parts.append(("Preamble", preamble))
    stack: list[tuple[int, str]] = []
    for index, match in enumerate(matches):
        level = len(match.group(1))
        title = match.group(2).strip()
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        content = body[start:end].strip()
        if content:
            parts.append((" > ".join(title for _, title in stack), content))
    return parts


def _windows(body: str, budget: int) -> list[str]:
    if token_count(body) <= budget:
        return [body]
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    pieces: list[str] = []
    buffer = ""
    overlap = ""

    def flush() -> None:
        nonlocal buffer, overlap
        if buffer.strip():
            pieces.append(buffer.strip())
            overlap = _tail(buffer, OVERLAP_TOKENS)
        buffer = overlap

    for paragraph in paragraphs:
        if token_count(paragraph) > budget:
            flush()
            for line in paragraph.splitlines():
                line = line.strip()
                if not line:
                    continue
                if token_count(line) > budget:
                    ids = _encoder().encode_ordinary(line)
                    step = max(budget - OVERLAP_TOKENS, 1)
                    for offset in range(0, len(ids), step):
                        pieces.append(_encoder().decode(ids[offset : offset + budget]))
                    overlap = ""
                    buffer = ""
                    continue
                candidate = f"{buffer}\n{line}".strip() if buffer else line
                if token_count(candidate) > budget:
                    flush()
                    buffer = f"{overlap}\n{line}".strip() if overlap else line
                else:
                    buffer = candidate
            continue
        candidate = f"{buffer}\n\n{paragraph}".strip() if buffer else paragraph
        if buffer and token_count(candidate) > budget:
            flush()
            buffer = f"{overlap}\n\n{paragraph}".strip() if overlap else paragraph
        else:
            buffer = candidate
    if buffer.strip():
        pieces.append(buffer.strip())
    return pieces or [body]


def chunk_file(path: Path) -> list[Chunk]:
    text = sources.read_text(path)
    if text is None:
        return []
    return _chunks(path, path.name, text)


def _chunks(path: Path, file_name: str, text: str) -> list[Chunk]:
    meta, body = parse_front_matter(text)
    ticket_re = re.compile(config.ticket_pattern())
    repo = repo_for(meta["globs"], meta["repo"])
    always = 1 if meta["alwaysApply"] else 0
    mtime = path.stat().st_mtime
    chunks: list[Chunk] = []
    used_paths: set[str] = set()
    for raw_path, content in _sections(body):
        # Two sibling headings with the same title would share a chunk key and overwrite each other.
        section_path = raw_path
        n = 1
        while section_path in used_paths:
            n += 1
            section_path = f"{raw_path} ({n})"
        used_paths.add(section_path)
        prefix = f"{path.stem} > {section_path}"
        budget = max(200, MAX_CHUNK_TOKENS - token_count(prefix) - 2)
        for index, piece in enumerate(_windows(content, budget)):
            text = f"{prefix}\n\n{piece}"
            tickets = ",".join(dict.fromkeys(match.group() for match in ticket_re.finditer(text)))
            digest = hashlib.sha256(f"{repo}\0{always}\0{tickets}\0{text}".encode("utf-8")).hexdigest()
            chunks.append(
                Chunk(
                    file=file_name,
                    section_path=section_path,
                    chunk_index=index,
                    text=text,
                    body=piece,
                    repo=repo,
                    tickets=tickets,
                    status=infer_status(section_path, piece),
                    always_apply=always,
                    mtime=mtime,
                    content_hash=digest,
                )
            )
    return chunks


def rule_files() -> list[Path]:
    return [path for _, path, _ in sources.documents()]


def reindex() -> dict[str, int]:
    target = config.db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # One writer per index. Readers can query committed files while an update is running.
    with target.with_name(target.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db = store.connect(target)
        try:
            return _reindex(db)
        finally:
            db.close()


def _reindex(db) -> dict[str, int]:
    store.init_schema(db)
    stats = {"files": 0, "chunks": 0, "embedded": 0, "unchanged": 0, "removed": 0}
    seen: set[str] = set()
    for name, path, text in sources.documents():
        chunks = _chunks(path, name, text)
        with db:
            _update_file(db, name, chunks, stats)
        seen.add(name)
        stats["files"] += 1
        print(f"Indexed {stats['files']} files, {stats['chunks']} chunks "
              f"({stats['embedded']} embedded)", file=sys.stderr, flush=True)

    with db:
        for name in store.indexed_files(db) - seen:
            for row in store.existing_for_file(db, name):
                store.delete_chunk(db, row["id"])
                stats["removed"] += 1
    config.pending_path().unlink(missing_ok=True)
    return stats


def _update_file(db, name: str, chunks: list[Chunk], stats: dict[str, int]) -> None:
    current = {(row["section_path"], row["chunk_index"]): row
               for row in store.existing_for_file(db, name)}
    changed: list[Chunk] = []
    for chunk in chunks:
        previous = current.pop((chunk.section_path, chunk.chunk_index), None)
        if previous and previous["content_hash"] == chunk.content_hash:
            stats["unchanged"] += 1
            continue
        if previous:
            store.delete_chunk(db, previous["id"])
            stats["removed"] += 1
        changed.append(chunk)
    for row in current.values():
        store.delete_chunk(db, row["id"])
        stats["removed"] += 1

    for start in range(0, len(changed), embeddings.BATCH_SIZE):
        batch = changed[start:start + embeddings.BATCH_SIZE]
        vectors = embeddings.embed_documents([chunk.text for chunk in batch])
        for chunk, vector in zip(batch, vectors, strict=True):
            chunk_id = store.insert_chunk(db, chunk.__dict__)
            store.set_embedding(db, chunk_id, vector)
        done = start + len(batch)
        if done % 100 == 0:
            print(f"  Embedded {done}/{len(changed)} chunks in this file", file=sys.stderr, flush=True)
    if chunks:
        store.touch_file(db, name, chunks[0].mtime)
    stats["chunks"] += len(chunks)
    stats["embedded"] += len(changed)
