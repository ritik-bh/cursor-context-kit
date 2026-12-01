from cursor_context_kit import contextmap, indexer, stats


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_budget_is_respected_and_citations_are_printed(model_home):
    from cursor_context_kit import retrieve

    write(
        model_home["context"] / "acme-api.mdc",
        "---\nrepo: acme-api\nalwaysApply: false\n---\n# Payments\n\n## Retry policy\n\n"
        + "Retry card timeouts with backoff. " * 300
        + "\n\n## Rate limits\n\nReturn 429 with Retry-After.\n",
    )
    indexer.reindex()
    text = retrieve.get_context("retry card timeouts", "acme-api", 400)
    assert "source: acme-api.mdc#" in text
    assert indexer.token_count(text) <= 400 + 60


def test_always_on_rules_are_never_returned(model_home):
    from cursor_context_kit import retrieve

    write(model_home["rules"] / "core.mdc", "---\nalwaysApply: true\n---\n# Core\n\nSecret gate text about retries.\n")
    write(model_home["context"] / "api.mdc", "# Retries\n\nRetry the call.\n")
    indexer.reindex()
    text = retrieve.get_context("retries", None, 4000)
    assert "Secret gate text" not in text


def test_map_groups_by_repo_and_writes_file(home):
    write(home["context"] / "acme-api.mdc", "---\nrepo: acme-api\nalwaysApply: false\n---\n# A\n")
    write(home["context"] / "acme-web.mdc", "---\nrepo: acme-web\nalwaysApply: false\n---\n# W\n")
    write(home["context"] / "git.mdc", "---\nalwaysApply: false\n---\n# G\n")
    assert contextmap.run(check=False) == 0
    text = (home["rules"] / "context-map.mdc").read_text(encoding="utf-8")
    assert "- acme-api: acme-api" in text
    assert "- acme-web: acme-web" in text
    assert "- shared: git" in text
    assert contextmap.run(check=True) == 0


def test_map_check_fails_when_stale(home):
    write(home["context"] / "acme-api.mdc", "---\nrepo: acme-api\n---\n# A\n")
    assert contextmap.run(check=True) == 1


def test_map_over_cap_is_not_written(home, monkeypatch):
    write(home["context"] / "acme-api.mdc", "---\nrepo: acme-api\n---\n# A\n")
    monkeypatch.setattr(contextmap, "MAX_TOKENS", 1)
    assert contextmap.run(check=False) == 1
    assert not (home["rules"] / "context-map.mdc").exists()


def test_stats_record_and_report(home):
    write(home["context"] / "acme-api.mdc", "---\nrepo: acme-api\n---\n# A\n\nSome text here.\n")
    assert "tokens returned in total: 0" in stats.report()
    stats.record("retry card timeouts", 1200)
    stats.record("rate limits", 800)
    report = stats.report()
    assert "Fetches recorded: 2, tokens returned in total: 2000." in report
    assert "Average tokens per fetch: 1000" in report
    assert "Last fetch: 800 tokens for: rate limits" in report
