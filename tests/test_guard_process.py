import pytest
from usage_monitor_for_claude import guard

def test_matches_claude_in_list():
    assert guard.is_claude_running(["explorer.exe", "claude.exe", "chrome.exe"]) is True

def test_no_match_when_absent():
    assert guard.is_claude_running(["explorer.exe", "chrome.exe"]) is False

def test_case_insensitive():
    assert guard.is_claude_running(["CLAUDE.EXE"]) is True

def test_ensure_raises_when_running(monkeypatch):
    monkeypatch.setattr(guard, "is_claude_running", lambda names=None: True)
    with pytest.raises(guard.ClaudeRunningError):
        guard.ensure_claude_not_running()

def test_ensure_passes_when_not_running(monkeypatch):
    monkeypatch.setattr(guard, "is_claude_running", lambda names=None: False)
    guard.ensure_claude_not_running()  # must not raise
