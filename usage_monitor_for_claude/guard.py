"""Safety primitives for account switching: process gate, atomic writes,
encrypted backup + rollback. Windows only."""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

from . import crypto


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


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_kernel32.Process32FirstW.restype = wintypes.BOOL
_kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_kernel32.Process32NextW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


def _running_process_names() -> list[str]:
    snap = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    names: list[str] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not _kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return names
        while True:
            names.append(entry.szExeFile)
            if not _kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
    finally:
        _kernel32.CloseHandle(snap)
    return names


def is_claude_running(names: Iterable[str] | None = None) -> bool:
    if names is None:
        names = _running_process_names()
    targets = {n.lower() for n in CLAUDE_PROCESS_NAMES}
    return any(n.lower() in targets for n in names)


def ensure_claude_not_running() -> None:
    if is_claude_running():
        raise ClaudeRunningError("Claude Code is running. Close it before switching accounts.")


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write `data` to `path` atomically via a temp file + os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)  # atomic on the same NTFS volume
    except Exception:
        tmp.unlink(missing_ok=True)  # best-effort: don't leave a stray .tmp
        raise


@dataclass
class Backup:
    dir: Path
    files: dict[str, Path] = field(default_factory=dict)  # original path -> .enc file

    def restore(self) -> None:
        # Decrypt everything first; if any decryption fails, write nothing.
        decrypted = {
            original: crypto.unprotect(enc.read_bytes())
            for original, enc in self.files.items()
        }
        for original, data in decrypted.items():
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
