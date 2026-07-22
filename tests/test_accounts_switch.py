import json
from pathlib import Path
import pytest
from usage_monitor_for_claude import accounts, guard

def _write_account(tmp_path, uuid, token, user, email):
    cfg = tmp_path / ".claude"; cfg.mkdir(exist_ok=True)
    (cfg / ".credentials.json").write_text(json.dumps({
        "claudeAiOauth": {"accessToken": token, "refreshToken": "rt-" + uuid}}))
    (tmp_path / ".claude.json").write_text(json.dumps({
        "userID": user,
        "oauthAccount": {"accountUuid": uuid, "emailAddress": email,
                         "displayName": email.split("@")[0]},
        "projects": {"/p": {"history": [uuid]}},
        "mcpServers": {"keep": {"x": 1}}}))

def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(guard, "is_claude_running", lambda names=None: False)

def test_switch_swaps_identity_only(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, "uuid-A", "tokA", "user-A", "a@x.com")
    accounts.save_slot(accounts.snapshot_current())
    _write_account(tmp_path, "uuid-B", "tokB", "user-B", "b@x.com")
    accounts.save_slot(accounts.snapshot_current())

    accounts.switch_to("uuid-A")

    creds = json.loads(accounts.credentials_path().read_text())
    cj = json.loads(accounts.claude_json_path().read_text())
    assert creds["claudeAiOauth"]["accessToken"] == "tokA"
    assert cj["oauthAccount"]["accountUuid"] == "uuid-A"
    assert cj["userID"] == "user-A"
    # non-identity keys preserved from whatever was on disk (account B's file):
    assert cj["projects"] == {"/p": {"history": ["uuid-B"]}}
    assert cj["mcpServers"] == {"keep": {"x": 1}}

def test_switch_refuses_when_claude_running(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    monkeypatch.setattr(guard, "is_claude_running", lambda names=None: True)
    _write_account(tmp_path, "uuid-A", "tokA", "user-A", "a@x.com")
    accounts.save_slot(accounts.snapshot_current())
    with pytest.raises(guard.ClaudeRunningError):
        accounts.switch_to("uuid-A")

def test_switch_missing_slot_raises(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, "uuid-A", "tokA", "user-A", "a@x.com")
    with pytest.raises(accounts.SlotNotFoundError):
        accounts.switch_to("uuid-ZZZ")

def test_switch_blocks_expired_refresh_token(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, "uuid-A", "tokA", "user-A", "a@x.com")
    # Save a slot whose refresh token already expired (epoch ms in the past):
    slot = accounts.snapshot_current()
    slot.credentials["refreshTokenExpiresAt"] = 1000  # ~1970, definitely past
    accounts.save_slot(slot)
    _write_account(tmp_path, "uuid-B", "tokB", "user-B", "b@x.com")  # current = B
    with pytest.raises(accounts.SlotExpiredError):
        accounts.switch_to("uuid-A")
    # Current account must be untouched:
    cj = json.loads(accounts.claude_json_path().read_text())
    assert cj["oauthAccount"]["accountUuid"] == "uuid-B"

def test_switch_rolls_back_on_verify_failure(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, "uuid-A", "tokA", "user-A", "a@x.com")
    accounts.save_slot(accounts.snapshot_current())
    _write_account(tmp_path, "uuid-B", "tokB", "user-B", "b@x.com")
    accounts.save_slot(accounts.snapshot_current())
    # Force verification to fail:
    monkeypatch.setattr(accounts, "active_account_uuid", lambda: "wrong")
    with pytest.raises(accounts.SwitchVerificationError):
        accounts.switch_to("uuid-A")
    # Files must be restored to account B (the pre-switch state):
    creds = json.loads(accounts.credentials_path().read_text())
    cj = json.loads(accounts.claude_json_path().read_text())
    assert creds["claudeAiOauth"]["accessToken"] == "tokB"
    assert cj["oauthAccount"]["accountUuid"] == "uuid-B"
