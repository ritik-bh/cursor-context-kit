"""Hybrid search: BM25 plus vectors, fused, then packed to a token budget."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import date

from . import config, embeddings, indexer, rerank, store

RRF_K = 60
POOL = 30
RERANK_POOL = 20
CANDIDATE_LIMIT = 80
REPO_BOOST = 1.75
OTHER_REPO_WEIGHT = 0.25
STALE_WEIGHT = 0.35
STALE_STATUS = {"superseded", "historical"}
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

_STOP = {
    "a", "an", "the", "to", "for", "of", "and", "or", "in", "on", "with",
    "when", "how", "from", "into", "is", "are", "be", "it", "as", "by",
    "at", "if", "do", "not", "this", "that", "use", "using", "add", "new",
}


@dataclass
class Hit:
    chunk_id: int
    file: str
    section_path: str
    chunk_index: int
    body: str
    repo: str
    status: str
    score: float

    @property
    def heading(self) -> str:
        return self.section_path.split(" > ")[-1]


def detect_repo(cwd: str | None = None) -> str:
    # The ctx launcher records the caller's folder in CTX_CWD before Python starts.
    cwd = cwd or os.environ.get("CTX_CWD") or None
    try:
        url = subprocess.check_output(
            ["git", "remote", "get-url", "origin"],
            cwd=cwd,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return ""
    match = re.search(r"[:/]([^/:]+?)(?:\.git)?$", url)
    return match.group(1) if match else ""


def _fts_query(task: str, lex: str = "") -> str:
    # Agent-supplied lex terms come first, so they win when the 16-term cap applies.
    words = re.findall(r"[A-Za-z0-9_]{3,}", f"{lex} {task}".lower())
    terms: list[str] = []
    seen: set[str] = set()
    for word in words:
        if word in _STOP or word in seen:
            continue
        seen.add(word)
        terms.append(word)
        if len(terms) == 16:
            break
    return " OR ".join(terms)


def _ranked(task: str, repo: str, lex: str = "", vec: str = "") -> list[Hit]:
    if config.pending_path().exists() or not config.db_path().is_file():
        return []
    db = store.connect(read_only=True)
    try:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM chunks WHERE always_apply = 0 LIMIT 1").fetchone():
            return []
        keyword_ids = [
            chunk_id
            for chunk_id, _score in store.search_fts(db, _fts_query(task, lex), CANDIDATE_LIMIT)
        ]
        vector = embeddings.embed_query(task)
        vector_ids = [
            chunk_id
            for chunk_id, _distance in store.search_vec(db, vector, CANDIDATE_LIMIT)
        ]
        paraphrase_ids: list[int] = []
        if vec.strip():
            paraphrase = embeddings.embed_query(vec)
            paraphrase_ids = [
                chunk_id
                for chunk_id, _distance in store.search_vec(db, paraphrase, CANDIDATE_LIMIT)
            ]
        rows = store.fetch_chunks(
            db, list(dict.fromkeys(keyword_ids + vector_ids + paraphrase_ids))
        )
    finally:
        db.close()

    def keep(chunk_id: int) -> bool:
        row = rows.get(chunk_id)
        return row is not None and not row["always_apply"]

    keyword_ids = [chunk_id for chunk_id in keyword_ids if keep(chunk_id)][:POOL]
    vector_ids = [chunk_id for chunk_id in vector_ids if keep(chunk_id)][:POOL]
    paraphrase_ids = [chunk_id for chunk_id in paraphrase_ids if keep(chunk_id)][:POOL]
    fused: dict[int, float] = {}
    for rank, chunk_id in enumerate(keyword_ids, start=1):
        fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
    for rank, chunk_id in enumerate(vector_ids, start=1):
        fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
    for rank, chunk_id in enumerate(paraphrase_ids, start=1):
        fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)

    hits: list[Hit] = []
    for chunk_id, score in fused.items():
        row = rows[chunk_id]
        chunk_repo = row["repo"] or ""
        if repo and chunk_repo == repo:
            score *= REPO_BOOST
        elif repo and chunk_repo and chunk_repo != repo:
            score *= OTHER_REPO_WEIGHT
        if (row["status"] or "") in STALE_STATUS:
            score *= STALE_WEIGHT
        hits.append(
            Hit(
                chunk_id=chunk_id,
                file=row["file"],
                section_path=row["section_path"],
                chunk_index=int(row["chunk_index"]),
                body=row["body"],
                repo=chunk_repo,
                status=row["status"] or "",
                score=score,
            )
        )
    _apply_recency(hits)
    hits.sort(key=lambda hit: hit.score, reverse=True)
    if rerank.enabled() and hits:
        hits = _rerank(task, hits)
    return hits


def _dates(text: str) -> list[date]:
    found: list[date] = []
    for value in _DATE.findall(text):
        try:
            found.append(date.fromisoformat(value))
        except ValueError:
            continue
    return found


def _section_date(hit: Hit) -> date | None:
    # The newest date in the heading wins; otherwise the newest in the first 500 characters.
    found = _dates(hit.heading) or _dates(hit.body[:500])
    return max(found) if found else None


def _recency_on() -> bool:
    return config.recency_on()


def _recency_max() -> float:
    return config.recency_max()


def _recency_half_life() -> float:
    return config.recency_half_life()


def recency_setting() -> str:
    if not _recency_on():
        return "off"
    return f"on, max drop {_recency_max()}, half-life {_recency_half_life()} days"


def _apply_recency(hits: list[Hit]) -> None:
    """Scale older dated sections down, relative to the newest dated candidate.

    On by default. CTX_RECENCY=0 turns it off.
    """
    if not _recency_on():
        return
    dated = {hit.chunk_id: _section_date(hit) for hit in hits}
    dates = [day for day in dated.values() if day is not None]
    if not dates:
        return
    newest = max(dates)
    max_drop, half_life = _recency_max(), _recency_half_life()
    for hit in hits:
        day = dated[hit.chunk_id]
        if day is None:
            continue
        age = (newest - day).days
        hit.score *= 1 - max_drop * (1 - 0.5 ** (age / half_life))


def _rerank(task: str, hits: list[Hit]) -> list[Hit]:
    """Re-score the top RERANK_POOL hits with the cross-encoder. Hits below the pool keep
    their order and are pushed under every pooled hit."""
    pool, rest = hits[:RERANK_POOL], hits[RERANK_POOL:]
    model_scores = rerank.scores(task, [f"{hit.heading}\n{hit.body}" for hit in pool])
    order = sorted(range(len(pool)), key=lambda i: model_scores[i], reverse=True)
    model_rank = {index: rank for rank, index in enumerate(order, start=1)}
    for index, hit in enumerate(pool):
        if rerank.mode() == "rerank":
            hit.score = 1.0 / (RRF_K + model_rank[index])
        else:
            hit.score = 1.0 / (RRF_K + index + 1) + 1.0 / (RRF_K + model_rank[index])
    for hit in rest:
        hit.score *= 0.001
    return sorted(pool + rest, key=lambda hit: hit.score, reverse=True)


def _blocks(hits: list[Hit]) -> list[tuple[float, str, str, str]]:
    grouped: dict[tuple[str, str], list[Hit]] = {}
    for hit in hits:
        grouped.setdefault((hit.file, hit.section_path), []).append(hit)
    blocks: list[tuple[float, str, str, str]] = []
    for (file_name, section_path), items in grouped.items():
        items.sort(key=lambda hit: hit.chunk_index)
        run = [items[0]]

        def flush(current: list[Hit]) -> None:
            body = "\n\n".join(item.body for item in current)
            score = max(item.score for item in current)
            heading = section_path
            blocks.append((score, file_name, heading, body))

        for item in items[1:]:
            if item.chunk_index == run[-1].chunk_index + 1:
                run.append(item)
            else:
                flush(run)
                run = [item]
        flush(run)
    blocks.sort(key=lambda block: block[0], reverse=True)
    return blocks


def _render(file_name: str, heading: str, body: str) -> str:
    return f"### {heading}\n\nsource: {file_name}#{heading}\n\n{body.strip()}\n"


def _fit(text: str, budget: int) -> str:
    ids = indexer._encoder().encode_ordinary(text)
    if len(ids) <= budget:
        return text
    return indexer._encoder().decode(ids[:budget]).rstrip() + "\n"


def get_context(
    task: str,
    repo: str | None = None,
    budget_tokens: int = 4000,
    lex: str = "",
    vec: str = "",
) -> str:
    chosen = repo or detect_repo()
    hits = _ranked(task, chosen, lex, vec)
    if not hits:
        return "No matching rule sections. Run ctx reindex to index your context files.\n"
    used = 0
    parts: list[str] = []
    header = f"Context for: {task}\n"
    if chosen:
        header += f"Repo boost: {chosen}\n"
    header += "\n"
    used += indexer.token_count(header)
    for _score, file_name, heading, body in _blocks(hits):
        rendered = _render(file_name, heading, body)
        cost = indexer.token_count(rendered)
        remaining = budget_tokens - used
        if remaining <= 80:
            break
        if cost > remaining:
            if parts:
                continue
            rendered = _fit(rendered, remaining)
            cost = indexer.token_count(rendered)
        parts.append(rendered)
        used += cost
    if not parts:
        return header + "No section fit the token budget.\n"
    return header + "\n".join(parts)


def search_rules(query: str, k: int = 8, repo: str | None = None, lex: str = "", vec: str = "") -> str:
    chosen = repo or detect_repo()
    hits = _ranked(query, chosen, lex, vec)[:k]
    if not hits:
        return "No matching rule sections.\n"
    lines = []
    for hit in hits:
        preview = re.sub(r"\s+", " ", hit.body).strip()[:400]
        lines.append(
            f"source: {hit.file}#{hit.heading}\nscore: {hit.score:.4f}\n{preview}\n"
        )
    return "\n".join(lines)


def get_section(path: str, heading: str) -> str:
    db = store.connect()
    try:
        store.init_schema(db)
        rows = store.sections_for(
            db,
            f"%{path.lower()}%",
            f"%{heading.lower()}%",
        )
    finally:
        db.close()
    if not rows:
        return f"No section matching {path} / {heading}.\n"
    grouped: dict[tuple[str, str], list] = {}
    for row in rows:
        grouped.setdefault((row["file"], row["section_path"]), []).append(row)

    def rank_key(item: tuple[tuple[str, str], list]) -> tuple[int, int, int]:
        (file_name, section_path), _chunks = item
        leaf = section_path.split(" > ")[-1].casefold()
        exact_leaf = 0 if leaf == heading.casefold() else 1
        exact_file = 0 if file_name.casefold() == path.casefold() else 1
        return (exact_file, exact_leaf, len(section_path))

    (file_name, section_path), chunks = min(grouped.items(), key=rank_key)
    chunks.sort(key=lambda row: row["chunk_index"])
    body = "\n\n".join(row["body"] for row in chunks)
    leaf = section_path.split(" > ")[-1]
    return f"### {section_path}\n\nsource: {file_name}#{leaf}\n\n{body.strip()}\n"
