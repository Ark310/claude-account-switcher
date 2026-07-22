import json
from pathlib import Path
import pytest
from usage_monitor_for_claude import accounts

def _setup_home(tmp_path, monkeypatch, uuid="uuid-A", email="a@x.com"):
    cfg = tmp_path / ".claude"
    cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    (cfg / ".credentials.json").write_text(json.dumps({
        "claudeAiOauth": {"accessToken": "tokA", "refreshToken": "rtA",
                          "subscriptionType": "max"}}))
    (tmp_path / ".claude.json").write_text(json.dumps({
        "userID": "user-A",
        "oauthAccount": {"accountUuid": uuid, "emailAddress": email,
                         "displayName": "Alice"},
        "projects": {"/some/proj": {"history": [1, 2, 3]}}}))
    return cfg

def test_snapshot_reads_identity(tmp_path, monkeypatch):
    _setup_home(tmp_path, monkeypatch)
    slot = accounts.snapshot_current()
    assert slot.account_uuid == "uuid-A"
    assert slot.id == "uuid-A"
    assert slot.email == "a@x.com"
    assert slot.credentials["accessToken"] == "tokA"
    assert slot.identity["userID"] == "user-A"

def test_save_and_list_slot_encrypted(tmp_path, monkeypatch):
    _setup_home(tmp_path, monkeypatch)
    accounts.save_slot(accounts.snapshot_current())
    blob = next(accounts.slots_dir().glob("*.bin"))
    assert b"tokA" not in blob.read_bytes()          # encrypted at rest
    slots = accounts.list_slots()
    assert [s.account_uuid for s in slots] == ["uuid-A"]

def test_active_detection(tmp_path, monkeypatch):
    _setup_home(tmp_path, monkeypatch)
    slot = accounts.snapshot_current()
    assert accounts.active_account_uuid() == "uuid-A"
    assert accounts.is_active(slot) is True

def test_snapshot_not_logged_in_raises(tmp_path, monkeypatch):
    cfg = tmp_path / ".claude"; cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    with pytest.raises(accounts.NotLoggedInError):
        accounts.snapshot_current()

def test_save_dedupes_by_uuid(tmp_path, monkeypatch):
    _setup_home(tmp_path, monkeypatch)
    accounts.save_slot(accounts.snapshot_current())
    accounts.save_slot(accounts.snapshot_current())   # same uuid again
    assert len(accounts.list_slots()) == 1

def test_snapshot_malformed_oauthaccount_raises_notloggedin(tmp_path, monkeypatch):
    cfg = tmp_path / ".claude"; cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    (cfg / ".credentials.json").write_text(json.dumps({
        "claudeAiOauth": {"accessToken": "tokA", "refreshToken": "rtA",
                          "subscriptionType": "max"}}))
    (tmp_path / ".claude.json").write_text(json.dumps({
        "oauthAccount": None, "userID": "u"}))
    with pytest.raises(accounts.NotLoggedInError):
        accounts.snapshot_current()

def test_active_uuid_none_when_oauthaccount_malformed(tmp_path, monkeypatch):
    cfg = tmp_path / ".claude"; cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / ".claude.json").write_text(json.dumps({"oauthAccount": None}))
    assert accounts.active_account_uuid() is None

def test_snapshot_and_active_uuid_degrade_when_claude_json_is_list(tmp_path, monkeypatch):
    cfg = tmp_path / ".claude"; cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    (cfg / ".credentials.json").write_text(json.dumps({
        "claudeAiOauth": {"accessToken": "tokA", "refreshToken": "rtA",
                          "subscriptionType": "max"}}))
    (tmp_path / ".claude.json").write_text(json.dumps([]))
    with pytest.raises(accounts.NotLoggedInError):
        accounts.snapshot_current()
    assert accounts.active_account_uuid() is None

def test_list_slots_skips_corrupt_file(tmp_path, monkeypatch):
    _setup_home(tmp_path, monkeypatch)
    accounts.save_slot(accounts.snapshot_current())   # one GOOD slot (uuid-A)

    # A second, corrupt slot file that cannot be DPAPI-unprotected/decoded.
    corrupt_path = accounts.slots_dir() / "corrupt-slot.bin"
    corrupt_path.write_bytes(b"not-a-valid-dpapi-blob")

    slots = accounts.list_slots()   # must not raise

    assert len(slots) == 1
    assert slots[0].account_uuid == "uuid-A"

def test_snapshot_rejects_nondict_credentials(tmp_path, monkeypatch):
    cfg = tmp_path / ".claude"; cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "data"))
    (cfg / ".credentials.json").write_text(json.dumps({"claudeAiOauth": None}))
    (tmp_path / ".claude.json").write_text(json.dumps({
        "userID": "user-A",
        "oauthAccount": {"accountUuid": "uuid-A", "emailAddress": "a@x.com",
                         "displayName": "Alice"}}))
    with pytest.raises(accounts.NotLoggedInError):
        accounts.snapshot_current()
