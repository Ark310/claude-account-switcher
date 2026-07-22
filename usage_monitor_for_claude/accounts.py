"""Account slot store: snapshot the logged-in account, persist encrypted
slots, and detect which slot is active. The switch operation lives in
Task 5 (appended to this module)."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, asdict, replace
from datetime import datetime, timezone
from pathlib import Path

from . import api, crypto, guard

log = logging.getLogger(__name__)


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


class NoUsableTokenError(RuntimeError):
    """The slot has no usable session: its access token is empty/expired and
    it could not be refreshed (no refresh token, or the refresh failed)."""


def has_usable_credentials(slot: Slot) -> bool:
    """True if the slot carries a non-empty refresh token - the durable
    credential a switch actually needs. A slot without one is a dead capture
    (saved before Claude Code wrote its tokens) and cannot authenticate."""
    return bool(slot.credentials.get("refreshToken"))


def _refresh_token_expired(slot: Slot) -> bool:
    exp = slot.credentials.get("refreshTokenExpiresAt")
    if not exp:
        return False  # unknown -> let Claude Code try to refresh
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    return float(exp) < now_ms


def _access_token_stale(oauth: dict) -> bool:
    """True if the access token is missing, empty, or within 60s of expiry."""
    if not oauth.get("accessToken"):
        return True
    exp = oauth.get("expiresAt")
    if not exp:
        return True  # no expiry info -> refresh to be safe
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    return float(exp) <= now_ms + 60_000


def _mint_from_refresh(oauth: dict) -> tuple[dict, bool]:
    """Exchange the refresh token for a fresh access token unconditionally.

    Returns ``(new_oauth, changed)``. ``changed`` is False (and the input is
    returned unchanged) when there is no refresh token or the exchange fails -
    callers decide how to handle the still-stale credentials.
    """
    refresh = oauth.get("refreshToken")
    if not refresh:
        return oauth, False
    resp = api.refresh_access_token(refresh)
    if resp.get("error") or not resp.get("access_token"):
        return oauth, False
    new = dict(oauth)
    new["accessToken"] = resp["access_token"]
    if resp.get("refresh_token"):
        new["refreshToken"] = resp["refresh_token"]
    if resp.get("expires_in"):
        new["expiresAt"] = int(
            (datetime.now(timezone.utc).timestamp() + float(resp["expires_in"])) * 1000)
    return new, True


def _ensure_fresh_oauth(oauth: dict) -> tuple[dict, bool]:
    """Refresh the access token only if it is stale. Returns ``(oauth, changed)``."""
    if not _access_token_stale(oauth):
        return oauth, False
    return _mint_from_refresh(oauth)


def refresh_active_credentials() -> bool:
    """Force-mint a fresh access token for the active account and write it
    back to ``.credentials.json`` (and its slot, if saved). Returns True when
    the on-disk access token changed. Used to self-heal a 401 during polling."""
    try:
        creds = _read_json(credentials_path())
    except (FileNotFoundError, json.JSONDecodeError):
        return False
    oauth = creds.get("claudeAiOauth") if isinstance(creds, dict) else None
    if not isinstance(oauth, dict):
        return False
    new, changed = _mint_from_refresh(oauth)
    if not changed:
        return False
    try:
        creds["claudeAiOauth"] = new
        guard.atomic_write_bytes(
            credentials_path(), json.dumps(creds, ensure_ascii=False).encode("utf-8"))
    except Exception:
        log.warning("refresh_active_credentials: minted a token but failed to "
                    "write it back", exc_info=True)
        return False
    _persist_refreshed_slot(new)
    return True


def _persist_refreshed_slot(oauth: dict) -> None:
    """If the active account is a saved slot, update its stored credentials so
    the next switch starts from the freshest tokens. Best-effort."""
    uuid = active_account_uuid()
    if not uuid:
        return
    path = slots_dir() / f"{uuid}.bin"
    if not path.exists():
        return
    try:
        slot = get_slot(uuid)
        save_slot(replace(slot, credentials=oauth))
    except Exception:
        # A failed refresh-persist must never break the caller. The freshest
        # token is still in .credentials.json and gets re-captured on the next
        # switch-away, so the slot self-corrects; log for diagnosis.
        log.warning("could not persist refreshed token to slot %s", uuid, exc_info=True)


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

    # Mint a fresh access token from the durable refresh token when the
    # snapshotted one is empty or expired (it is ephemeral). Only hits the
    # network when actually stale, so a still-valid slot switches offline.
    # Done before any file write so we can refuse cleanly with nothing touched.
    oauth_to_write, refreshed = _ensure_fresh_oauth(target.credentials)
    if not oauth_to_write.get("accessToken"):
        raise NoUsableTokenError(target.label)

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
        # 3a. Replace credentials wholesale (with the freshened token).
        guard.atomic_write_bytes(
            credentials_path(),
            json.dumps({"claudeAiOauth": oauth_to_write},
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

    # Persist a refreshed/rotated token back into the slot so the next switch
    # starts from the newest credentials (best-effort; never fail the switch).
    if refreshed:
        try:
            save_slot(replace(target, credentials=oauth_to_write))
        except Exception:
            # The freshened token is already in .credentials.json; a failed
            # slot write self-corrects on the next switch-away. Log, don't fail.
            log.warning("switch: could not persist refreshed token to slot %s",
                        target.id, exc_info=True)

    guard.prune_backups(backups_dir())
    return target
