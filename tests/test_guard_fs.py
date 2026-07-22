from pathlib import Path

import pytest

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

def test_restore_writes_nothing_if_any_backup_unreadable(tmp_path):
    a = tmp_path / "a.json"; a.write_bytes(b"AAA")
    b = tmp_path / "b.json"; b.write_bytes(b"BBB")
    backups = tmp_path / "backups"
    backup = guard.create_backup([a, b], backups)

    a.write_bytes(b"changed-A")
    b.write_bytes(b"changed-B")

    # Corrupt the LATER file's .enc so crypto.unprotect() raises for it only
    # after the earlier file (a) would already have been written in a
    # file-by-file implementation.
    corrupted_enc = backup.files[str(b)]
    original_bytes = corrupted_enc.read_bytes()
    mutated = bytearray(original_bytes)
    mutated[-1] ^= 0xFF
    corrupted_enc.write_bytes(bytes(mutated))

    with pytest.raises(OSError):
        backup.restore()

    # Neither file should have been touched: all-or-nothing restore.
    assert a.read_bytes() == b"changed-A"
    assert b.read_bytes() == b"changed-B"
