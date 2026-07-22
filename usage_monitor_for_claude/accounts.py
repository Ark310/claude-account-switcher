"""Account slot store: snapshot the logged-in account, persist encrypted
slots, and detect which slot is active. The switch operation lives in
Task 5 (appended to this module)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

from . import crypto, guard


class NotLoggedInError(RuntimeError):
    """No usable Claude credentials/identity are present on disk."""


class SlotNotFoundError(KeyError):
    """Requested slot id does not exist."""


@dataclass
class Slot:
    id: str
    label: str
    email: str
    account_uuid: str
    captured_at: str
    credentials: dict   # the claudeAiOauth object
    identity: dict      # {"oauthAccount": {...}, "userID": ...}

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "Slot":
        return cls(**json.loads(s))


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))


def credentials_path() -> Path:
    return config_dir() / ".credentials.json"


def claude_json_path() -> Path:
    return config_dir().parent / ".claude.json"


def data_dir() -> Path:
    override = os.environ.get("CLAUDE_SWITCHER_DATA_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "ClaudeAccountSwitcher"


def slots_dir() -> Path:
    return data_dir() / "slots"


def backups_dir() -> Path:
    return data_dir() / "backups"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def snapshot_current() -> Slot:
    try:
        creds = _read_json(credentials_path())
        oauth = creds["claudeAiOauth"]
        if not isinstance(oauth, dict):
            raise NotLoggedInError("claudeAiOauth missing or malformed")
        cj = _read_json(claude_json_path())
        acct = cj["oauthAccount"]
        uuid = acct["accountUuid"]
    except (FileNotFoundError, KeyError, TypeError,
            AttributeError, json.JSONDecodeError) as exc:
        raise NotLoggedInError(str(exc)) from exc
    return Slot(
        id=uuid,
        label=acct.get("displayName") or acct.get("emailAddress") or uuid,
        email=acct.get("emailAddress", ""),
        account_uuid=uuid,
        captured_at=datetime.now(timezone.utc).isoformat(),
        credentials=oauth,
        identity={"oauthAccount": acct, "userID": cj.get("userID")},
    )


def save_slot(slot: Slot) -> None:
    slots_dir().mkdir(parents=True, exist_ok=True)
    path = slots_dir() / f"{slot.id}.bin"          # id == account_uuid => dedupes
    guard.atomic_write_bytes(path, crypto.protect(slot.to_json().encode("utf-8")))


def list_slots() -> list[Slot]:
    d = slots_dir()
    if not d.exists():
        return []
    out: list[Slot] = []
    for f in sorted(d.glob("*.bin")):
        try:
            out.append(Slot.from_json(crypto.unprotect(f.read_bytes()).decode("utf-8")))
        except Exception:
            # A single corrupt/undecryptable slot file must not hide every
            # other (good) account - skip it and keep going.
            continue
    return out


def get_slot(slot_id: str) -> Slot:
    path = slots_dir() / f"{slot_id}.bin"
    if not path.exists():
        raise SlotNotFoundError(slot_id)
    return Slot.from_json(crypto.unprotect(path.read_bytes()).decode("utf-8"))


def active_account_uuid() -> str | None:
    try:
        return _read_json(claude_json_path()).get("oauthAccount", {}).get("accountUuid")
    except (FileNotFoundError, json.JSONDecodeError, TypeError, AttributeError):
        return None


def is_active(slot: Slot) -> bool:
    return slot.account_uuid == active_account_uuid()


class SwitchVerificationError(RuntimeError):
    """Post-switch verification failed; changes were rolled back."""


class SlotExpiredError(RuntimeError):
    """Target slot's refresh token has expired; it needs a fresh login."""


def _refresh_token_expired(slot: Slot) -> bool:
    exp = slot.credentials.get("refreshTokenExpiresAt")
    if not exp:
        return False  # unknown -> let Claude Code try to refresh
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    return float(exp) < now_ms


def switch_to(slot_id: str) -> Slot:
    """Atomically make `slot_id` the active account. Refuses while Claude
    Code is running; re-snapshots the outgoing account; backs up, writes,
    verifies, and rolls back on any failure."""
    guard.ensure_claude_not_running()

    # Self-switch short-circuit: if slot_id is already the active account
    # AND it exists as a saved slot, this is a no-op. Returning early here
    # (before any writes) is what protects a token Claude Code may have
    # refreshed on disk since the slot was last saved - the normal switch
    # path below would overwrite that fresh token with the stale stored
    # one. If the slot doesn't exist, fall through so the normal
    # SlotNotFoundError path still applies.
    if slot_id == active_account_uuid() and (slots_dir() / f"{slot_id}.bin").exists():
        return get_slot(slot_id)

    target = get_slot(slot_id)  # raises SlotNotFoundError
    if _refresh_token_expired(target):
        raise SlotExpiredError(target.label)

    # 1. Re-snapshot the currently-active account so a token Claude Code
    #    refreshed since last snapshot is not lost.
    try:
        save_slot(snapshot_current())
    except NotLoggedInError:
        pass

    # 2. Encrypted backup as a rollback point.
    backup = guard.create_backup(
        [credentials_path(), claude_json_path()], backups_dir())

    try:
        # 3a. Replace credentials wholesale.
        guard.atomic_write_bytes(
            credentials_path(),
            json.dumps({"claudeAiOauth": target.credentials},
                       ensure_ascii=False).encode("utf-8"))

        # 3b. Surgically replace ONLY oauthAccount + userID in .claude.json.
        cj = _read_json(claude_json_path())
        cj["oauthAccount"] = target.identity["oauthAccount"]
        cj["userID"] = target.identity["userID"]
        guard.atomic_write_bytes(
            claude_json_path(),
            json.dumps(cj, ensure_ascii=False).encode("utf-8"))

        # 4. Verify.
        if active_account_uuid() != target.account_uuid:
            raise SwitchVerificationError(
                "active account did not become the target after write")
        _read_json(credentials_path())  # must parse
    except Exception:
        backup.restore()
        raise

    guard.prune_backups(backups_dir())
    return target
