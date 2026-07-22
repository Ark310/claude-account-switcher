import pytest
from usage_monitor_for_claude import switch_ui, accounts, guard

class FakeSlot:
    def __init__(self, uuid, label): self.account_uuid = uuid; self.id = uuid; self.label = label; self.email = label + "@x"

def test_menu_marks_active_and_titles():
    slots = [FakeSlot("uuid-A", "Alice"), FakeSlot("uuid-B", "Bob")]
    items = switch_ui.build_account_menu_items(
        slots, "uuid-B", on_switch=lambda sid: None, on_save=lambda: None)
    # first two items are the accounts, last is "Save current as slot"
    assert "Alice" in items[0].text and "●" not in items[0].text  # inactive: no dot
    assert "Bob" in items[1].text and "●" in items[1].text        # active: dot
    assert "Save current" in items[-1].text

def test_menu_switch_callback_passes_slot_id():
    captured = {}
    slots = [FakeSlot("uuid-A", "Alice")]
    items = switch_ui.build_account_menu_items(
        slots, "uuid-A", on_switch=lambda sid: captured.setdefault("id", sid),
        on_save=lambda: None)
    items[0](None)   # pystray.MenuItem.__call__(icon) invokes the action(icon, item)
    assert captured["id"] == "uuid-A"

def test_do_switch_reports_claude_running(monkeypatch):
    msgs = []
    monkeypatch.setattr(accounts, "switch_to",
                        lambda sid: (_ for _ in ()).throw(guard.ClaudeRunningError("x")))
    ok = switch_ui.do_switch("uuid-A", notify=lambda t, m: msgs.append((t, m)))
    assert ok is False and msgs and "Claude" in msgs[0][1]

def test_do_switch_success(monkeypatch):
    monkeypatch.setattr(accounts, "switch_to", lambda sid: FakeSlot("uuid-A", "Alice"))
    msgs = []
    ok = switch_ui.do_switch("uuid-A", notify=lambda t, m: msgs.append((t, m)))
    assert ok is True and "Alice" in msgs[0][1]

def test_list_slots_safe_returns_data(monkeypatch):
    fake_slots = [FakeSlot("uuid-A", "Alice"), FakeSlot("uuid-B", "Bob")]
    monkeypatch.setattr(accounts, "list_slots", lambda: fake_slots)
    monkeypatch.setattr(accounts, "active_account_uuid", lambda: "uuid-A")
    slots, active = switch_ui.list_slots_safe()
    assert slots == fake_slots
    assert active == "uuid-A"

def test_list_slots_safe_swallows_list_error(monkeypatch):
    def boom():
        raise Exception("boom")
    monkeypatch.setattr(accounts, "list_slots", boom)
    slots, active = switch_ui.list_slots_safe()
    assert slots == []

def test_list_slots_safe_swallows_active_error(monkeypatch):
    def boom():
        raise Exception("boom")
    monkeypatch.setattr(accounts, "active_account_uuid", boom)
    slots, active = switch_ui.list_slots_safe()
    assert active is None

def test_do_save_current_reports_generic_failure(monkeypatch):
    fake = FakeSlot("uuid-A", "Alice")
    # Give it a usable refresh token so it passes the empty-slot guard and
    # actually reaches save_slot (whose failure this test exercises).
    fake.credentials = {"refreshToken": "rt"}
    monkeypatch.setattr(accounts, "snapshot_current", lambda: fake)
    def boom(slot):
        raise Exception("disk full")
    monkeypatch.setattr(accounts, "save_slot", boom)
    msgs = []
    ok = switch_ui.do_save_current(notify=lambda t, m: msgs.append((t, m)))
    assert ok is False
    assert msgs and ("Not saved" in msgs[0][1] or "Exception" in msgs[0][1])
