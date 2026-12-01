import pytest

from cursor_context_kit import config


def test_defaults_point_inside_home(home, monkeypatch):
    monkeypatch.delenv("CTX_CONTEXT_DIR")
    monkeypatch.setenv("HOME", str(home["ctx_home"].parent))
    assert config.context_dir().name == "cursor-context"
    assert config.ticket_pattern() == r"[A-Z][A-Z0-9]+-\d+"
    assert config.tracker() == "none"


def test_config_file_is_used_when_env_is_unset(home, monkeypatch):
    monkeypatch.delenv("CTX_CONTEXT_DIR")
    (home["ctx_home"] / "config.toml").write_text(
        'context_dir = "/data/playbooks"\ntracker = "jira"\nticket_pattern = \'[A-Z]+-\\d+\'\n',
        encoding="utf-8",
    )
    assert str(config.context_dir()) == "/data/playbooks"
    assert config.tracker() == "jira"
    assert config.ticket_pattern() == r"[A-Z]+-\d+"


def test_environment_overrides_config_file(home, monkeypatch):
    (home["ctx_home"] / "config.toml").write_text('tracker = "jira"\n', encoding="utf-8")
    monkeypatch.setenv("CTX_TRACKER", "github")
    assert config.tracker() == "github"


def test_recency_and_rerank_defaults(home):
    assert config.recency_on() is True
    assert config.recency_max() == 0.15
    assert config.recency_half_life() == 180.0
    assert config.rerank_on() is False
    assert config.rerank_mode() == "rrf"


def test_invalid_ticket_pattern_names_the_setting(home, monkeypatch):
    monkeypatch.setenv("CTX_TICKET_PATTERN", "[A-Z+")
    with pytest.raises(ValueError, match="ticket_pattern"):
        config.ticket_pattern()


def test_db_path_follows_override(home, monkeypatch, tmp_path):
    target = tmp_path / "elsewhere.db"
    monkeypatch.setenv("CTX_INDEX_DB", str(target))
    assert config.db_path() == target
