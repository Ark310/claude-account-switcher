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
