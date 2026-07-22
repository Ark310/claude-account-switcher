# Claude Account Switcher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a one-click, offline account-switching layer to a fork of `jens-duttke/usage-monitor-for-claude`, so two people sharing one Windows login can each work under their own Claude account without re-doing the browser login.

**Architecture:** Fork the upstream MIT tray app (Python · pystray · Pillow · pywebview · requests · PyInstaller) and add three stdlib-only modules — `crypto.py` (DPAPI), `guard.py` (process gate + atomic FS + backup/rollback), `accounts.py` (slot store, snapshot, switch) — plus tray-menu and popup UI hooks. A "switch" replaces `.credentials.json` wholesale and surgically swaps only `oauthAccount`/`userID` in `.claude.json`; all other keys (projects, history, settings, MCP) are preserved.

**Tech Stack:** Python 3.10+ · pystray · Pillow · pywebview · requests (all inherited from upstream). New modules use only the standard library (`ctypes`, `json`, `os`, `pathlib`). Tests: pytest. Packaging: PyInstaller.

## Global Constraints

- **Platform: Windows only.** DPAPI (`Crypt32.dll`) and the process guard (Toolhelp32) are Windows-specific. Tests run on Windows.
- **Python floor: 3.10+** (upstream uses `X | Y` union type syntax).
- **No new third-party dependencies.** New code is standard-library only; do not add pip packages beyond upstream's `pystray`, `pillow`, `pywebview`, `requests`.
- **Slot identity:** a slot's `id` **equals** the account's `accountUuid`. Storage file is `slots/<accountUuid>.bin`.
- **Config dir resolution:** honor `CLAUDE_CONFIG_DIR` (env), default `~/.claude`. `.credentials.json` is inside it; `.claude.json` is its parent directory (`<config_dir>/../.claude.json`).
- **Data dir resolution:** `CLAUDE_SWITCHER_DATA_DIR` (env) if set, else `%LOCALAPPDATA%\ClaudeAccountSwitcher`.
- **`.claude.json` invariant:** after a switch, every key **except** `oauthAccount` and `userID` must be deep-equal to before. Only those two change.
- **Encryption at rest:** every slot blob and every backup file is DPAPI-encrypted (CurrentUser scope).
- **Never log tokens.** No `accessToken`/`refreshToken` in logs, exceptions, or notifications.

---

### Task 1: Fork base + test harness

**Files:**
- Create: whole repo working tree (vendored upstream) alongside existing `docs/`
- Create: `tests/` directory, `pytest.ini`
- Create: `NOTICE.md` (attribution)

**Interfaces:**
- Consumes: nothing.
- Produces: the `usage_monitor_for_claude/` package on disk; a working `pytest` run; a Python venv with all runtime deps installed.

- [ ] **Step 1: Clone upstream into a temp dir**

```bash
cd ~/projects/claude-account-switcher
git clone --depth 1 https://github.com/jens-duttke/usage-monitor-for-claude /tmp/umfc-src
```

- [ ] **Step 2: Copy upstream tree into our repo (excluding its .git), keep our docs/**

```bash
cd ~/projects/claude-account-switcher
cp -r /tmp/umfc-src/. ./
rm -rf ./.git-upstream 2>/dev/null; rm -rf ./umfc-src/.git 2>/dev/null
# ensure upstream LICENSE is preserved; do NOT overwrite our docs/
ls usage_monitor_for_claude/ && ls LICENSE
```

- [ ] **Step 3: Create Python venv and install runtime + test deps**

```bash
cd ~/projects/claude-account-switcher
py -3 -m venv .venv
./.venv/Scripts/python -m pip install --upgrade pip
# install upstream requirements if present, else the four known deps:
./.venv/Scripts/python -m pip install -r requirements.txt || ./.venv/Scripts/python -m pip install pystray pillow pywebview requests
./.venv/Scripts/python -m pip install pytest
```

- [ ] **Step 4: Add pytest config**

Create `pytest.ini`:
```ini
[pytest]
testpaths = tests
python_files = test_*.py
addopts = -q
```

- [ ] **Step 5: Add attribution NOTICE.md**

Create `NOTICE.md`:
```markdown
# Attribution

This project is a fork of **usage-monitor-for-claude** by jens-duttke
(https://github.com/jens-duttke/usage-monitor-for-claude), MIT License.
See `LICENSE` for the original terms. The account-switching layer
(`crypto.py`, `guard.py`, `accounts.py`, and related UI hooks) is added
on top and is likewise MIT-licensed.
```

- [ ] **Step 6: Verify the package imports and pytest runs**

Run:
```bash
./.venv/Scripts/python -c "import usage_monitor_for_claude, usage_monitor_for_claude.api as a; print('ok', a.CLAUDE_CREDENTIALS)"
./.venv/Scripts/python -m pytest
```
Expected: prints `ok <path>`; pytest reports "no tests ran" (exit 5) or collects upstream tests — either is fine as long as import succeeds.

- [ ] **Step 7: Add a .gitignore and commit the fork base**

Create `.gitignore`:
```gitignore
.venv/
__pycache__/
*.pyc
build/
dist/
*.spec.bak
```

```bash
git add -A
git commit -m "Vendor upstream usage-monitor-for-claude (MIT) as fork base + test harness"
```

---

### Task 2: `crypto.py` — DPAPI encrypt/decrypt

**Files:**
- Create: `usage_monitor_for_claude/crypto.py`
- Test: `tests/test_crypto.py`

**Interfaces:**
- Consumes: nothing (stdlib `ctypes`).
- Produces: `protect(data: bytes) -> bytes`, `unprotect(blob: bytes) -> bytes`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_crypto.py`:
```python
import pytest
from usage_monitor_for_claude import crypto

def test_roundtrip_preserves_bytes():
    secret = b'{"accessToken":"abc123","x":"\xc3\xa9"}'
    blob = crypto.protect(secret)
    assert blob != secret            # actually encrypted
    assert crypto.unprotect(blob) == secret

def test_tampered_blob_raises():
    blob = bytearray(crypto.protect(b"hello world payload"))
    blob[-1] ^= 0xFF                 # corrupt last byte
    with pytest.raises(OSError):
        crypto.unprotect(bytes(blob))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_crypto.py -v`
Expected: FAIL — `ModuleNotFoundError: usage_monitor_for_claude.crypto`.

- [ ] **Step 3: Write the implementation**

Create `usage_monitor_for_claude/crypto.py`:
```python
"""Windows DPAPI encryption (CurrentUser scope) for account slot storage.

No third-party dependency: calls Crypt32.dll via ctypes. Windows only.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_crypt32.CryptProtectData.argtypes = [
    ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
_crypt32.CryptProtectData.restype = wintypes.BOOL
_crypt32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
    ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
    wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
_crypt32.CryptUnprotectData.restype = wintypes.BOOL
_kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
_kernel32.LocalFree.restype = wintypes.HLOCAL

_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _to_blob(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    blob = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf  # return buf so the caller keeps it alive


def _from_blob(blob: DATA_BLOB) -> bytes:
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        _kernel32.LocalFree(blob.pbData)


def protect(data: bytes) -> bytes:
    blob_in, _buf = _to_blob(data)
    blob_out = DATA_BLOB()
    if not _crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out)):
        raise ctypes.WinError(ctypes.get_last_error())
    return _from_blob(blob_out)


def unprotect(blob: bytes) -> bytes:
    blob_in, _buf = _to_blob(blob)
    blob_out = DATA_BLOB()
    if not _crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out)):
        raise ctypes.WinError(ctypes.get_last_error())
    return _from_blob(blob_out)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python -m pytest tests/test_crypto.py -v`
Expected: PASS (2 passed). `WinError` is a subclass of `OSError`, so the tamper test passes.

- [ ] **Step 5: Commit**

```bash
git add usage_monitor_for_claude/crypto.py tests/test_crypto.py
git commit -m "feat: DPAPI encrypt/decrypt via ctypes (crypto.py)"
```

---

### Task 2b: `guard.py` — Claude-running process gate

**Files:**
- Create: `usage_monitor_for_claude/guard.py`
- Test: `tests/test_guard_process.py`

**Interfaces:**
- Consumes: nothing (stdlib `ctypes`).
- Produces: `is_claude_running(names: Iterable[str] | None = None) -> bool`, `ensure_claude_not_running() -> None`, `class ClaudeRunningError(RuntimeError)`, `CLAUDE_PROCESS_NAMES: set[str]`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_guard_process.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_guard_process.py -v`
Expected: FAIL — `ModuleNotFoundError: usage_monitor_for_claude.guard`.

- [ ] **Step 3: Write the implementation (process gate portion)**

Create `usage_monitor_for_claude/guard.py`:
```python
"""Safety primitives for account switching: process gate, atomic writes,
encrypted backup + rollback. Windows only."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Iterable


class ClaudeRunningError(RuntimeError):
    """Raised when a switch is attempted while Claude Code is running."""


CLAUDE_PROCESS_NAMES = {"claude.exe"}

_TH32CS_SNAPPROCESS = 0x00000002


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def _running_process_names() -> list[str]:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    snap = k.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    names: list[str] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not k.Process32FirstW(snap, ctypes.byref(entry)):
            return names
        while True:
            names.append(entry.szExeFile)
            if not k.Process32NextW(snap, ctypes.byref(entry)):
                break
    finally:
        k.CloseHandle(snap)
    return names


def is_claude_running(names: Iterable[str] | None = None) -> bool:
    if names is None:
        names = _running_process_names()
    targets = {n.lower() for n in CLAUDE_PROCESS_NAMES}
    return any(n.lower() in targets for n in names)


def ensure_claude_not_running() -> None:
    if is_claude_running():
        raise ClaudeRunningError("Claude Code is running. Close it before switching accounts.")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python -m pytest tests/test_guard_process.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add usage_monitor_for_claude/guard.py tests/test_guard_process.py
git commit -m "feat: Claude-running process gate (guard.py)"
```

---

### Task 3: `guard.py` — atomic write + encrypted backup/rollback

**Files:**
- Modify: `usage_monitor_for_claude/guard.py` (append)
- Test: `tests/test_guard_fs.py`

**Interfaces:**
- Consumes: `crypto.protect`, `crypto.unprotect`.
- Produces: `atomic_write_bytes(path: Path, data: bytes) -> None`; `create_backup(paths: list[Path], backups_root: Path) -> Backup`; `class Backup` with `.restore() -> None`; `prune_backups(backups_root: Path, keep: int = 10) -> None`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_guard_fs.py`:
```python
from pathlib import Path
from usage_monitor_for_claude import guard

def test_atomic_write_creates_and_replaces(tmp_path):
    p = tmp_path / "f.json"
    guard.atomic_write_bytes(p, b"one")
    assert p.read_bytes() == b"one"
    guard.atomic_write_bytes(p, b"two")
    assert p.read_bytes() == b"two"
    assert not (tmp_path / "f.json.tmp").exists()

def test_backup_restore_roundtrip(tmp_path):
    a = tmp_path / "a.json"; a.write_bytes(b"AAA")
    b = tmp_path / "b.json"; b.write_bytes(b"BBB")
    backups = tmp_path / "backups"
    backup = guard.create_backup([a, b], backups)
    a.write_bytes(b"changed-A"); b.write_bytes(b"changed-B")
    backup.restore()
    assert a.read_bytes() == b"AAA"
    assert b.read_bytes() == b"BBB"

def test_backup_files_are_encrypted(tmp_path):
    a = tmp_path / "a.json"; a.write_bytes(b"SENSITIVE-TOKEN")
    backups = tmp_path / "backups"
    guard.create_backup([a], backups)
    enc = next((backups).rglob("*.enc"))
    assert b"SENSITIVE-TOKEN" not in enc.read_bytes()  # not plaintext on disk

def test_prune_keeps_newest(tmp_path):
    backups = tmp_path / "backups"
    a = tmp_path / "a.json"; a.write_bytes(b"x")
    for _ in range(5):
        guard.create_backup([a], backups)
    guard.prune_backups(backups, keep=2)
    assert len(list(backups.iterdir())) == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_guard_fs.py -v`
Expected: FAIL — `AttributeError: module ... has no attribute 'atomic_write_bytes'`.

- [ ] **Step 3: Append the implementation to `guard.py`**

Add these imports at the top of `usage_monitor_for_claude/guard.py` (below the existing `from __future__` line):
```python
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import crypto
```

Append to `usage_monitor_for_claude/guard.py`:
```python
def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write `data` to `path` atomically via a temp file + os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)  # atomic on the same NTFS volume


@dataclass
class Backup:
    dir: Path
    files: dict[str, Path] = field(default_factory=dict)  # original path -> .enc file

    def restore(self) -> None:
        for original, enc in self.files.items():
            data = crypto.unprotect(enc.read_bytes())
            atomic_write_bytes(Path(original), data)


def create_backup(paths: list[Path], backups_root: Path) -> Backup:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-") + f"{time.perf_counter_ns():x}"
    bdir = Path(backups_root) / stamp
    bdir.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}
    for p in paths:
        p = Path(p)
        if p.exists():
            enc = bdir / (p.name + ".enc")
            enc.write_bytes(crypto.protect(p.read_bytes()))
            files[str(p)] = enc
    return Backup(bdir, files)


def prune_backups(backups_root: Path, keep: int = 10) -> None:
    root = Path(backups_root)
    if not root.exists():
        return
    dirs = sorted((d for d in root.iterdir() if d.is_dir()),
                  key=lambda d: d.name, reverse=True)
    for old in dirs[keep:]:
        for f in old.iterdir():
            f.unlink()
        old.rmdir()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `./.venv/Scripts/python -m pytest tests/test_guard_fs.py -v`
Expected: PASS (4 passed). The stamp uses a monotonic suffix so rapid successive backups get distinct directory names.

- [ ] **Step 5: Commit**

```bash
git add usage_monitor_for_claude/guard.py tests/test_guard_fs.py
git commit -m "feat: atomic write + encrypted backup/rollback (guard.py)"
```

---

### Task 4: `accounts.py` — slot store, snapshot, active detection

**Files:**
- Create: `usage_monitor_for_claude/accounts.py`
- Test: `tests/test_accounts_store.py`

**Interfaces:**
- Consumes: `crypto.protect/unprotect`, `guard.atomic_write_bytes`.
- Produces:
  - `@dataclass Slot(id, label, email, account_uuid, captured_at, credentials: dict, identity: dict)` with `to_json() -> str` / `from_json(s: str) -> Slot`.
  - Path helpers: `config_dir() -> Path`, `credentials_path() -> Path`, `claude_json_path() -> Path`, `data_dir() -> Path`, `slots_dir() -> Path`, `backups_dir() -> Path`.
  - `class NotLoggedInError(RuntimeError)`, `class SlotNotFoundError(KeyError)`.
  - `snapshot_current() -> Slot`; `save_slot(slot: Slot) -> None`; `list_slots() -> list[Slot]`; `get_slot(slot_id: str) -> Slot`; `active_account_uuid() -> str | None`; `is_active(slot: Slot) -> bool`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_accounts_store.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_accounts_store.py -v`
Expected: FAIL — `ModuleNotFoundError: usage_monitor_for_claude.accounts`.

- [ ] **Step 3: Write the implementation**

Create `usage_monitor_for_claude/accounts.py`:
```python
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
        cj = _read_json(claude_json_path())
        acct = cj["oauthAccount"]
        uuid = acct["accountUuid"]
    except (FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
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
        out.append(Slot.from_json(crypto.unprotect(f.read_bytes()).decode("utf-8")))
    return out


def get_slot(slot_id: str) -> Slot:
    path = slots_dir() / f"{slot_id}.bin"
    if not path.exists():
        raise SlotNotFoundError(slot_id)
    return Slot.from_json(crypto.unprotect(path.read_bytes()).decode("utf-8"))


def active_account_uuid() -> str | None:
    try:
        return _read_json(claude_json_path()).get("oauthAccount", {}).get("accountUuid")
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def is_active(slot: Slot) -> bool:
    return slot.account_uuid == active_account_uuid()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `./.venv/Scripts/python -m pytest tests/test_accounts_store.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add usage_monitor_for_claude/accounts.py tests/test_accounts_store.py
git commit -m "feat: encrypted account slot store + snapshot + active detection (accounts.py)"
```

---

### Task 5: `accounts.py` — the guarded, atomic switch

**Files:**
- Modify: `usage_monitor_for_claude/accounts.py` (append)
- Test: `tests/test_accounts_switch.py`

**Interfaces:**
- Consumes: `guard.ensure_claude_not_running`, `guard.create_backup`, `guard.atomic_write_bytes`, `guard.prune_backups`, and all Task 4 helpers.
- Produces: `class SwitchVerificationError(RuntimeError)`; `class SlotExpiredError(RuntimeError)`; `switch_to(slot_id: str) -> Slot` (returns the now-active slot).

- [ ] **Step 1: Write the failing test**

Create `tests/test_accounts_switch.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_accounts_switch.py -v`
Expected: FAIL — `AttributeError: module ... has no attribute 'switch_to'`.

- [ ] **Step 3: Append the switch implementation to `accounts.py`**

Append to `usage_monitor_for_claude/accounts.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `./.venv/Scripts/python -m pytest tests/test_accounts_switch.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Run the whole suite**

Run: `./.venv/Scripts/python -m pytest -v`
Expected: PASS (all tasks 2–5 green).

- [ ] **Step 6: Commit**

```bash
git add usage_monitor_for_claude/accounts.py tests/test_accounts_switch.py
git commit -m "feat: guarded atomic account switch with verify + rollback (accounts.py)"
```

---

### Task 6: Tray menu integration

**Files:**
- Create: `usage_monitor_for_claude/switch_ui.py` (pure, testable menu builder + handlers)
- Modify: `usage_monitor_for_claude/app.py` (wire the submenu into the existing `pystray.Menu`)
- Test: `tests/test_switch_ui.py`

**Interfaces:**
- Consumes: `accounts.list_slots`, `accounts.active_account_uuid`, `accounts.switch_to`, `accounts.snapshot_current`, `accounts.save_slot`, `guard.ClaudeRunningError`, `pystray.MenuItem`.
- Produces:
  - `build_account_menu_items(slots, active_uuid, on_switch, on_save) -> list[pystray.MenuItem]`
  - `do_switch(slot_id, notify) -> bool` and `do_save_current(notify) -> bool` (thin handlers; `notify(title, msg)` callback isolates UI toast from logic).

- [ ] **Step 1: Write the failing test**

Create `tests/test_switch_ui.py`:
```python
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
    items[0].action(None, items[0])   # invoke pystray action(icon, item)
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_switch_ui.py -v`
Expected: FAIL — `ModuleNotFoundError: usage_monitor_for_claude.switch_ui`.

- [ ] **Step 3: Write `switch_ui.py`**

Create `usage_monitor_for_claude/switch_ui.py`:
```python
"""Pure, testable glue between the account store and the tray menu."""
from __future__ import annotations

from typing import Callable

import pystray

from . import accounts, guard

_ACTIVE_DOT = "● "  # ●


def build_account_menu_items(
    slots, active_uuid, on_switch: Callable[[str], None],
    on_save: Callable[[], None]
) -> list[pystray.MenuItem]:
    items: list[pystray.MenuItem] = []
    for slot in slots:
        prefix = _ACTIVE_DOT if slot.account_uuid == active_uuid else ""
        label = f"{prefix}{slot.label}"
        sid = slot.account_uuid
        items.append(pystray.MenuItem(
            label, (lambda _icon, _item, _sid=sid: on_switch(_sid))))
    items.append(pystray.MenuItem("Save current as slot",
                                  lambda _icon, _item: on_save()))
    return items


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
    except Exception as exc:  # rollback already happened inside switch_to
        notify("Switch failed", f"Rolled back. ({type(exc).__name__})")
        return False
    notify("Switched account", f"Now active: {slot.label}")
    return True


def do_save_current(notify: Callable[[str, str], None]) -> bool:
    try:
        slot = accounts.snapshot_current()
        accounts.save_slot(slot)
    except accounts.NotLoggedInError:
        notify("Cannot save", "No Claude account is currently logged in.")
        return False
    notify("Account saved", f"Saved slot: {slot.label}")
    return True
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `./.venv/Scripts/python -m pytest tests/test_switch_ui.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Wire the submenu into `app.py`**

In `usage_monitor_for_claude/app.py`, add near the other imports:
```python
from . import accounts, switch_ui
```

Find where the `pystray.Menu(...)` is constructed inside `UsageMonitorForClaude` (the menu that already contains `on_show_popup`, autostart, restart, quit). Insert an "Accounts" submenu **above** the "Restart" item. Because pystray evaluates a callable menu lazily, define it as a method and reference it so the slot list refreshes on each open:
```python
    def _accounts_submenu(self):
        slots = accounts.list_slots()
        active = accounts.active_account_uuid()
        return pystray.Menu(*switch_ui.build_account_menu_items(
            slots, active,
            on_switch=self.on_switch_account,
            on_save=self.on_save_slot))

    def on_switch_account(self, slot_id):
        if switch_ui.do_switch(slot_id, self._notify):
            self.update(force=True)      # refresh usage for the new account
            self.icon.update_menu()

    def on_save_slot(self):
        switch_ui.do_save_current(self._notify)
        self.icon.update_menu()

    def _notify(self, title, message):
        try:
            self.icon.notify(message, title)
        except Exception:
            pass
```
Then add this line into the `pystray.Menu(...)` items, above `Restart`:
```python
            pystray.MenuItem("Accounts", pystray.Menu(lambda: self._accounts_submenu())),
```
> Note: if the surrounding menu is built once in `__init__`, wrap the accounts entry with a lazy submenu (`pystray.Menu(lambda: ...)`) as shown so it re-reads slots each time it opens. If `_notify` collides with an existing helper, reuse the existing notification method instead.

- [ ] **Step 6: Smoke-test the app launches and the menu builds**

Run:
```bash
./.venv/Scripts/python -c "import usage_monitor_for_claude.app as a; m=a.UsageMonitorForClaude(); print('menu ok')"
```
Expected: prints `menu ok` with no exception (constructing the app builds the menu). If the constructor starts the tray loop, instead run the full app briefly and confirm the tray icon shows an **Accounts** submenu listing saved slots with ● on the active one, plus **Save current as slot**.

- [ ] **Step 7: Commit**

```bash
git add usage_monitor_for_claude/switch_ui.py usage_monitor_for_claude/app.py tests/test_switch_ui.py
git commit -m "feat: Accounts submenu (switch + save) in tray (switch_ui.py, app.py)"
```

---

### Task 7: Popup panel — account list + Switch buttons

**Files:**
- Modify: `usage_monitor_for_claude/popup.py` (`_PopupApi` methods + config injection)
- Modify: `usage_monitor_for_claude/popup/popup.html` (render slots + buttons)
- Create: `usage_monitor_for_claude/popup_view.py` (pure view model)
- Test: `tests/test_popup_view.py`

**Interfaces:**
- Consumes: `accounts.list_slots`, `accounts.active_account_uuid`, `switch_ui.do_switch`, `switch_ui.do_save_current`.
- Produces: `slots_to_view(slots, active_uuid) -> list[dict]` → each `{"id","label","email","active": bool}`; `_PopupApi.switch_account(slot_id) -> dict`, `_PopupApi.save_slot() -> dict`, `_PopupApi.list_accounts() -> list[dict]`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_popup_view.py`:
```python
from usage_monitor_for_claude import popup_view

class S:
    def __init__(self, u, l): self.id=u; self.account_uuid=u; self.label=l; self.email=l+"@x"

def test_slots_to_view_marks_active():
    view = popup_view.slots_to_view([S("A","Alice"), S("B","Bob")], "A")
    assert view == [
        {"id": "A", "label": "Alice", "email": "Alice@x", "active": True},
        {"id": "B", "label": "Bob", "email": "Bob@x", "active": False},
    ]

def test_slots_to_view_empty():
    assert popup_view.slots_to_view([], None) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python -m pytest tests/test_popup_view.py -v`
Expected: FAIL — `ModuleNotFoundError: usage_monitor_for_claude.popup_view`.

- [ ] **Step 3: Write `popup_view.py`**

Create `usage_monitor_for_claude/popup_view.py`:
```python
"""Pure view model for the popup's account section."""
from __future__ import annotations


def slots_to_view(slots, active_uuid) -> list[dict]:
    return [
        {"id": s.account_uuid, "label": s.label, "email": s.email,
         "active": s.account_uuid == active_uuid}
        for s in slots
    ]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python -m pytest tests/test_popup_view.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Add bridge methods to `_PopupApi` in `popup.py`**

Add imports near the top of `usage_monitor_for_claude/popup.py`:
```python
from . import accounts, switch_ui, popup_view
```
Add these methods to the `_PopupApi` class:
```python
    def list_accounts(self):
        return popup_view.slots_to_view(
            accounts.list_slots(), accounts.active_account_uuid())

    def switch_account(self, slot_id):
        ok = switch_ui.do_switch(slot_id, notify=lambda t, m: None)
        return {"ok": ok, "accounts": self.list_accounts()}

    def save_slot(self):
        ok = switch_ui.do_save_current(notify=lambda t, m: None)
        return {"ok": ok, "accounts": self.list_accounts()}
```
In `_init_config()` (the dict sent to JS `init(...)`), add the initial account list:
```python
        config["accounts"] = self.list_accounts()
```

- [ ] **Step 6: Render the account section in `popup/popup.html`**

In `usage_monitor_for_claude/popup/popup.html`, add a container inside the body:
```html
<div id="accounts"></div>
```
And in the page script, add a renderer and hook it into `init(config)` and `updateData(data)`:
```html
<script>
function renderAccounts(list) {
  const el = document.getElementById('accounts');
  if (!el) return;
  el.innerHTML = '<div class="acct-title">Accounts</div>' + (list || []).map(a =>
    '<div class="acct-row">' +
      '<span>' + (a.active ? '● ' : '') + a.label + '</span>' +
      (a.active ? '<em>active</em>'
                : '<button onclick="switchAccount(\'' + a.id + '\')">Switch</button>') +
    '</div>').join('') +
    '<div class="acct-row"><button onclick="saveSlot()">Save current as slot</button></div>';
}
function switchAccount(id) {
  pywebview.api.switch_account(id).then(r => renderAccounts(r.accounts));
}
function saveSlot() {
  pywebview.api.save_slot().then(r => renderAccounts(r.accounts));
}
// call renderAccounts(config.accounts) at the end of init(), and
// renderAccounts(data.accounts) at the end of updateData() if present.
</script>
```
Wire the two calls: at the end of the existing `init(config)` function add `renderAccounts(config.accounts);` and, if `updateData` receives accounts, add `if (data.accounts) renderAccounts(data.accounts);`.

- [ ] **Step 7: Run the full suite**

Run: `./.venv/Scripts/python -m pytest -v`
Expected: PASS (all tests green).

- [ ] **Step 8: Manual smoke test of the popup**

Launch the app (`./.venv/Scripts/pythonw -m usage_monitor_for_claude` or the normal entry), left-click the tray icon, and confirm the popup shows an **Accounts** section listing slots with a **Switch** button on inactive ones and **active** on the current one, plus **Save current as slot**. (With Claude Code closed, clicking **Switch** should change the active marker.)

- [ ] **Step 9: Commit**

```bash
git add usage_monitor_for_claude/popup.py usage_monitor_for_claude/popup_view.py usage_monitor_for_claude/popup/popup.html tests/test_popup_view.py
git commit -m "feat: account list + Switch/Save buttons in popup (popup_view.py, popup.py, popup.html)"
```

---

### Task 8: Packaging + end-to-end verification

**Files:**
- Modify: `README.md` (document the switcher + one-time setup)
- Verify: PyInstaller build includes the new modules (they are imported, so bundled automatically) and the `popup/` assets (already bundled upstream).

**Interfaces:**
- Consumes: everything above.
- Produces: a portable `.exe` and a documented setup flow.

- [ ] **Step 1: Full test suite green**

Run: `./.venv/Scripts/python -m pytest -v`
Expected: PASS (all).

- [ ] **Step 2: Build the exe (reuse upstream build)**

Run:
```bash
./.venv/Scripts/python -m pip install pyinstaller
./.venv/Scripts/python build.py   # upstream build script; or: pyinstaller usage_monitor_for_claude.spec
ls dist/
```
Expected: a `.exe` appears under `dist/`. If PyInstaller misses `crypto`/`guard`/`accounts`/`switch_ui`/`popup_view`, they are plain imported modules and should be collected automatically; if the `.spec` uses an explicit module list, add these five names to it.

- [ ] **Step 3: End-to-end manual test (two real accounts)**

1. Logged in as account 1, run the exe → tray icon appears, popup shows current account + usage.
2. Menu/popup → **Save current as slot**.
3. In Claude Code: `/logout`, `/login` as account 2. Save that as a slot too.
4. Close all Claude Code windows. Use the tray → **Switch** to account 1.
5. Open Claude Code → confirm it is account 1, and a previously-open project's history/instructions are intact.
6. Confirm the usage gauge now reflects account 1.
7. With Claude Code open, attempt a switch → confirm it is refused with the "Close Claude Code first" toast.

- [ ] **Step 4: Document in README**

Add a "Account Switcher" section to `README.md` describing: one-time setup (save each account as a slot after logging in normally), that switching is offline/instant, that projects/history are shared and untouched, that switches are refused while Claude Code runs, and that slots + backups are DPAPI-encrypted under `%LOCALAPPDATA%\ClaudeAccountSwitcher`.

- [ ] **Step 5: Commit**

```bash
git add README.md
git commit -m "docs: account switcher setup + usage; verify packaging"
```

---

## Notes for the implementer

- **`.claude.json` formatting:** we re-serialize with `json.dumps` (no indent). This preserves every key/value but may change whitespace/ordering versus Claude Code's own writer. That is functionally fine — Claude Code parses it as JSON. The integration test asserts *key/value* preservation, not byte identity.
- **Backups contain tokens** and are therefore DPAPI-encrypted, same as slots. Never write plaintext credentials outside the two Claude files themselves.
- **Inactive-account usage** in the tray/popup is out of scope for these tasks (primary display is the active account). If added later, reuse each slot's stored `accessToken` against `api.fetch_usage`, tolerating 401 (expired) by showing "—".
- **If upstream file layouts differ** from the interface summaries (function names, where the `pystray.Menu` is built, the popup `init`/`updateData` hooks), adapt the wiring in Tasks 6–7 to the actual code; the pure modules (`crypto`, `guard`, `accounts`, `switch_ui`, `popup_view`) and their tests are independent of upstream internals.
