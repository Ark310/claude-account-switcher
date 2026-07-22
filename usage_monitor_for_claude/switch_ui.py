"""Pure, testable glue between the account store and the tray menu."""
from __future__ import annotations

from typing import Callable

import pystray

from . import accounts, guard

_ACTIVE_DOT = "● "  # ●


def _make_switch_action(sid: str, on_switch: Callable[[str], None]):
    # A plain lambda with a `_sid=sid` default still reports argcount 3 to
    # pystray's action-arity inspection (defaults count toward
    # co_argcount), which raises ValueError. A nested closure keeps the
    # action itself at exactly (icon, item).
    def action(icon, item):
        return on_switch(sid)
    return action


def build_account_menu_items(
    slots, active_uuid, on_switch: Callable[[str], None],
    on_save: Callable[[], None]
) -> list[pystray.MenuItem]:
    items: list[pystray.MenuItem] = []
    for slot in slots:
        prefix = _ACTIVE_DOT if slot.account_uuid == active_uuid else ""
        label = f"{prefix}{slot.label}"
        items.append(pystray.MenuItem(
            label, _make_switch_action(slot.account_uuid, on_switch)))
    items.append(pystray.MenuItem("Save current as slot",
                                  lambda _icon, _item: on_save()))
    return items


def list_slots_safe() -> tuple[list, str | None]:
    """Return (slots, active_uuid) for the menu, never raising.

    A corrupted/undecryptable slot file must not crash the tray thread.
    """
    try:
        slots = accounts.list_slots()
    except Exception:
        slots = []
    try:
        active = accounts.active_account_uuid()
    except Exception:
        active = None
    return slots, active


def do_switch(slot_id: str, notify: Callable[[str, str], None]) -> bool:
    try:
        slot = accounts.switch_to(slot_id)
    except guard.ClaudeRunningError:
        notify("Cannot switch", "Claude Code is running. Close it first.")
        return False
    except accounts.SlotNotFoundError:
        notify("Cannot switch", "That account slot no longer exists.")
        return False
    except accounts.SlotExpiredError:
        notify("Cannot switch", "That account needs re-login (session expired). "
                                "Log in to it once in Claude Code, then Save it again.")
        return False
    except accounts.NoUsableTokenError:
        notify("Cannot switch", "That account has no valid saved session. Open Claude "
                                "Code as that account, send one prompt, then Save it again.")
        return False
    except Exception as exc:  # rollback already happened inside switch_to
        notify("Switch failed", f"Rolled back. ({type(exc).__name__})")
        return False
    notify("Switched account", f"Now active: {slot.label}")
    return True


def do_save_current(notify: Callable[[str, str], None]) -> bool:
    try:
        slot = accounts.snapshot_current()
    except accounts.NotLoggedInError:
        notify("Cannot save", "No Claude account is currently logged in.")
        return False
    if not accounts.has_usable_credentials(slot):
        # Captured before Claude Code wrote its tokens (e.g. right after
        # /login) - saving it would produce a dead slot that can't authenticate.
        notify("Not fully logged in",
               "This account isn't ready to save yet. In Claude Code, send one "
               "prompt as this account so it stores its login, then Save again.")
        return False
    try:
        accounts.save_slot(slot)
    except Exception as exc:
        notify("Save failed", f"Not saved. ({type(exc).__name__})")
        return False
    notify("Account saved", f"Saved slot: {slot.label}")
    return True
