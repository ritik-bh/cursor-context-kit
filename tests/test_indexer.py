from cursor_context_kit import indexer


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_front_matter_reads_repo_globs_and_always_apply(tmp_path):
    text = (
        "---\n"
        "description: >-\n"
        "  Playbook for the api\n"
        "  with folded text\n"
        "repo: acme-api\n"
        "alwaysApply: false\n"
        "---\n"
        "# Title\n"
    )
    meta, body = indexer.parse_front_matter(text)
    assert meta["repo"] == "acme-api"
    assert meta["alwaysApply"] is False
    assert meta["description"] == "Playbook for the api with folded text"
    assert body.startswith("# Title")


def test_missing_front_matter_gives_defaults():
    meta, body = indexer.parse_front_matter("# Just a heading\n")
    assert meta == {"description": "", "globs": "", "alwaysApply": False, "repo": ""}
    assert body == "# Just a heading\n"


def test_repo_for_prefers_declared_then_glob_then_empty():
    assert indexer.repo_for("", "acme-api") == "acme-api"
    assert indexer.repo_for("**/payments-service/**", "") == "payments-service"
    assert indexer.repo_for("**/src/**", "") == ""
    assert indexer.repo_for("", "") == ""


def test_headings_inside_code_fences_are_not_sections(tmp_path):
    body = "# Real\n\nIntro line.\n\n```bash\n# not a heading\necho hi\n```\n\n## Next\n\nMore.\n"
    sections = [path for path, _content in indexer._sections(body)]
    assert sections == ["Real", "Real > Next"]


def test_repeated_headings_are_numbered_not_dropped(tmp_path, home):
    rule = write(home["context"] / "notes.mdc", "# Notes\n\n## Deploy\n\nFirst.\n\n## Deploy\n\nSecond.\n")
    chunks = indexer.chunk_file(rule)
    paths = sorted({chunk.section_path for chunk in chunks})
    assert "Notes > Deploy" in paths
    assert "Notes > Deploy (2)" in paths


def test_ticket_pattern_comes_from_config(home, monkeypatch):
    monkeypatch.setenv("CTX_TICKET_PATTERN", r"WIDGET-\d+")
    rule = write(home["context"] / "tickets.mdc", "# Work\n\nSee WIDGET-42 and ABC-1.\n")
    chunks = indexer.chunk_file(rule)
    assert chunks[0].tickets == "WIDGET-42"


def test_rule_files_context_folder_wins_and_map_is_skipped(home):
    write(home["context"] / "acme-api.mdc", "# From context\n")
    write(home["rules"] / "acme-api.mdc", "# From rules\n")
    write(home["rules"] / "other.mdc", "# Other\n")
    write(home["rules"] / "context-map.mdc", "# Map\n")
    names = {path.name: path for path in indexer.rule_files()}
    assert sorted(names) == ["acme-api.mdc", "other.mdc"]
    assert names["acme-api.mdc"].parent == home["context"]


def test_reindex_is_incremental(model_home):
    write(model_home["context"] / "alpha.mdc", "# One\n\nAlpha text.\n")
    first = indexer.reindex()
    assert first["embedded"] >= 1
    again = indexer.reindex()
    assert again["embedded"] == 0
    assert again["unchanged"] >= 1


def test_text_sources_and_relative_citations(home):
    from cursor_context_kit import contextmap, sources

    context = home["context"]
    write(context / "one" / "notes.txt", "First <|endoftext|> note.")
    write(context / "two" / "notes.txt", "Second note.")
    (context / "custom.anything").write_bytes("A Unicode note".encode("utf-16"))
    write(context / "manual", "No extension needed")
    write(context / "README.md", "# Maintainer notes")
    write(context / ".hidden", "ignored")
    write(context / "archived.mdc.bak-20261112", "old")
    (context / "image.bin").write_bytes(b"abc\x00def")
    write(home["rules"] / "unrelated.txt", "other")
    found = {name: text for name, _, text in sources.documents()}
    assert set(found) == {"one/notes.txt", "two/notes.txt", "custom.anything", "manual", "README.md"}
    assert found["custom.anything"] == "A Unicode note"
    assert "one/notes.txt" in contextmap.build()


def test_interrupted_file_rolls_back_and_completed_files_resume(home, monkeypatch):
    import pytest
    from cursor_context_kit import embeddings, store

    write(home["context"] / "a.txt", "Completed file.")
    write(home["context"] / "b.txt", "\n".join(f"# Section {n}\nBody {n}." for n in range(7)))
    calls = []

    def embed(texts):
        calls.append(len(texts))
        if len(calls) == 3:
            raise RuntimeError("interrupted")
        return [[0.0] * embeddings.DIMENSIONS for _ in texts]

    monkeypatch.setattr(embeddings, "embed_documents", embed)
    with pytest.raises(RuntimeError, match="interrupted"):
        indexer.reindex()
    db = store.connect()
    try:
        assert store.indexed_files(db) == {"a.txt"}
        for table in ("chunks", "chunks_fts", "vec_chunks"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 1
    finally:
        db.close()
    assert calls == [1, 4, 3]
    assert indexer.reindex() == {"files": 2, "chunks": 8, "embedded": 7, "unchanged": 1, "removed": 0}


def test_first_query_only_searches_saved_index(model_home, monkeypatch, capsys):
    from cursor_context_kit import cli, sources

    write(model_home["context"] / "nested" / "guide.txt", "Use the amber deployment switch.")
    indexer.reindex()

    def no_scan():
        raise AssertionError("a query scanned the context directory")

    monkeypatch.setattr(sources, "documents", no_scan)
    monkeypatch.setattr(indexer.embeddings, "embed_documents", lambda _: [[0.0] * 384])
    assert cli.main(["query", "amber deployment switch"]) == 0
    assert "source: nested/guide.txt#Document" in capsys.readouterr().out
