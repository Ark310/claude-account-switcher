"""Tests for OAuth refresh-on-switch: minting a fresh access token from the
durable refresh token so a switch produces working credentials regardless of
how old (or empty) the slot's snapshotted access token is."""
import json
import time

import pytest

from usage_monitor_for_claude import accounts, api, guard, switch_ui


# --- api.refresh_access_token ------------------------------------------------

class _FakeResp:
    def __init__(self, status, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            err = requests.HTTPError(f'HTTP {self.status_code}')
            err.response = self
            raise err


def test_refresh_access_token_success(monkeypatch):
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured['url'] = url
        captured['body'] = json
        return _FakeResp(200, {'access_token': 'fresh-AT', 'refresh_token': 'rot-RT', 'expires_in': 28800})

    monkeypatch.setattr(api.requests, 'post', fake_post)
    out = api.refresh_access_token('old-RT')
    assert out['access_token'] == 'fresh-AT'
    assert captured['url'] == api.OAUTH_TOKEN_URL
    assert captured['body']['grant_type'] == 'refresh_token'
    assert captured['body']['refresh_token'] == 'old-RT'
    assert captured['body']['client_id'] == api.OAUTH_CLIENT_ID


def test_refresh_access_token_empty_makes_no_call(monkeypatch):
    def boom(*a, **k):
        raise AssertionError('should not hit the network for an empty token')
    monkeypatch.setattr(api.requests, 'post', boom)
    out = api.refresh_access_token('')
    assert 'error' in out


def test_refresh_access_token_401_is_auth_error(monkeypatch):
    monkeypatch.setattr(api.requests, 'post', lambda *a, **k: _FakeResp(401, {'error': {'message': 'bad'}}))
    out = api.refresh_access_token('rt')
    assert out.get('auth_error') is True


def test_refresh_access_token_429_is_rate_limited(monkeypatch):
    monkeypatch.setattr(api.requests, 'post', lambda *a, **k: _FakeResp(429, {}, {'Retry-After': '30'}))
    out = api.refresh_access_token('rt')
    assert out.get('rate_limited') is True
    assert out.get('retry_after') == 30


def test_refresh_access_token_200_without_token_is_error(monkeypatch):
    monkeypatch.setattr(api.requests, 'post', lambda *a, **k: _FakeResp(200, {'token_type': 'bearer'}))
    out = api.refresh_access_token('rt')
    assert 'error' in out


# --- accounts freshening helpers --------------------------------------------

def test_has_usable_credentials():
    good = accounts.Slot('u', 'L', 'e', 'u', 't', {'refreshToken': 'x'}, {})
    dead = accounts.Slot('u', 'L', 'e', 'u', 't', {'refreshToken': ''}, {})
    assert accounts.has_usable_credentials(good) is True
    assert accounts.has_usable_credentials(dead) is False


def test_access_token_stale():
    now_ms = time.time() * 1000
    assert accounts._access_token_stale({'accessToken': ''}) is True
    assert accounts._access_token_stale({'accessToken': 'x'}) is True  # no expiresAt
    assert accounts._access_token_stale({'accessToken': 'x', 'expiresAt': now_ms - 1000}) is True
    assert accounts._access_token_stale({'accessToken': 'x', 'expiresAt': now_ms + 3600_000}) is False


def test_mint_from_refresh_updates_fields(monkeypatch):
    monkeypatch.setattr(accounts.api, 'refresh_access_token',
                        lambda rt: {'access_token': 'AT2', 'refresh_token': 'RT2', 'expires_in': 100})
    new, changed = accounts._mint_from_refresh({'accessToken': '', 'refreshToken': 'RT1'})
    assert changed is True
    assert new['accessToken'] == 'AT2'
    assert new['refreshToken'] == 'RT2'
    assert new['expiresAt'] > time.time() * 1000


def test_mint_from_refresh_no_refresh_token_is_noop(monkeypatch):
    monkeypatch.setattr(accounts.api, 'refresh_access_token',
                        lambda rt: (_ for _ in ()).throw(AssertionError('no call')))
    new, changed = accounts._mint_from_refresh({'accessToken': '', 'refreshToken': ''})
    assert changed is False


def test_mint_from_refresh_api_error_is_noop(monkeypatch):
    monkeypatch.setattr(accounts.api, 'refresh_access_token', lambda rt: {'error': 'rate limited'})
    orig = {'accessToken': 'old', 'refreshToken': 'RT'}
    new, changed = accounts._mint_from_refresh(orig)
    assert changed is False and new == orig


# --- switch_to freshening ----------------------------------------------------

def _write_account(tmp_path, uuid, at, rt, user, email):
    cfg = tmp_path / '.claude'
    cfg.mkdir(exist_ok=True)
    (cfg / '.credentials.json').write_text(json.dumps({
        'claudeAiOauth': {'accessToken': at, 'refreshToken': rt,
                          'expiresAt': time.time() * 1000 + 3600_000}}))
    (tmp_path / '.claude.json').write_text(json.dumps({
        'userID': user,
        'oauthAccount': {'accountUuid': uuid, 'emailAddress': email, 'displayName': email.split('@')[0]},
        'projects': {'/p': {}}}))


def _env(tmp_path, monkeypatch):
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(tmp_path / '.claude'))
    monkeypatch.setenv('CLAUDE_SWITCHER_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setattr(guard, 'is_claude_running', lambda names=None: False)


def test_switch_mints_fresh_token_when_slot_access_token_empty(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    # Account B active on disk with a real token.
    _write_account(tmp_path, 'uuid-B', 'tokB', 'rtB', 'user-B', 'b@x.com')
    # Save an ARK-like slot for A: empty access token, but a valid refresh token.
    slot_a = accounts.Slot('uuid-A', 'A', 'a@x.com', 'uuid-A', 't',
                           {'accessToken': '', 'refreshToken': 'rtA',
                            'refreshTokenExpiresAt': time.time() * 1000 + 9e8},
                           {'oauthAccount': {'accountUuid': 'uuid-A', 'emailAddress': 'a@x.com'},
                            'userID': 'user-A'})
    accounts.save_slot(slot_a)

    minted = {'access_token': 'FRESH-A', 'refresh_token': 'rtA2', 'expires_in': 28800}
    monkeypatch.setattr(accounts.api, 'refresh_access_token', lambda rt: minted)

    accounts.switch_to('uuid-A')

    creds = json.loads(accounts.credentials_path().read_text())['claudeAiOauth']
    assert creds['accessToken'] == 'FRESH-A'          # minted, not the empty snapshot
    assert json.loads(accounts.claude_json_path().read_text())['oauthAccount']['accountUuid'] == 'uuid-A'
    # rotated refresh token persisted back to the slot
    assert accounts.get_slot('uuid-A').credentials['refreshToken'] == 'rtA2'


def test_switch_raises_no_usable_token_when_empty_and_refresh_fails(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, 'uuid-B', 'tokB', 'rtB', 'user-B', 'b@x.com')
    slot_a = accounts.Slot('uuid-A', 'A', 'a@x.com', 'uuid-A', 't',
                           {'accessToken': '', 'refreshToken': 'rtA'},
                           {'oauthAccount': {'accountUuid': 'uuid-A'}, 'userID': 'user-A'})
    accounts.save_slot(slot_a)
    monkeypatch.setattr(accounts.api, 'refresh_access_token', lambda rt: {'error': 'rate limited'})

    with pytest.raises(accounts.NoUsableTokenError):
        accounts.switch_to('uuid-A')
    # Nothing was written: account B still active.
    assert json.loads(accounts.claude_json_path().read_text())['oauthAccount']['accountUuid'] == 'uuid-B'
    assert json.loads(accounts.credentials_path().read_text())['claudeAiOauth']['accessToken'] == 'tokB'


def test_switch_skips_network_when_slot_token_valid(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, 'uuid-B', 'tokB', 'rtB', 'user-B', 'b@x.com')
    # Slot A already has a valid (future-expiry) access token -> no refresh call.
    slot_a = accounts.Slot('uuid-A', 'A', 'a@x.com', 'uuid-A', 't',
                           {'accessToken': 'tokA', 'refreshToken': 'rtA',
                            'expiresAt': time.time() * 1000 + 3600_000},
                           {'oauthAccount': {'accountUuid': 'uuid-A'}, 'userID': 'user-A'})
    accounts.save_slot(slot_a)
    monkeypatch.setattr(accounts.api, 'refresh_access_token',
                        lambda rt: (_ for _ in ()).throw(AssertionError('should not refresh a valid token')))
    accounts.switch_to('uuid-A')
    assert json.loads(accounts.credentials_path().read_text())['claudeAiOauth']['accessToken'] == 'tokA'


def test_refresh_active_credentials_writes_new_token(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    _write_account(tmp_path, 'uuid-B', 'STALE', 'rtB', 'user-B', 'b@x.com')
    monkeypatch.setattr(accounts.api, 'refresh_access_token',
                        lambda rt: {'access_token': 'HEALED', 'expires_in': 28800})
    assert accounts.refresh_active_credentials() is True
    assert json.loads(accounts.credentials_path().read_text())['claudeAiOauth']['accessToken'] == 'HEALED'


# --- switch_ui guards --------------------------------------------------------

def test_do_save_current_refuses_dead_slot(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    # Active creds have an EMPTY refresh token (dead capture state).
    cfg = tmp_path / '.claude'
    cfg.mkdir(exist_ok=True)
    (cfg / '.credentials.json').write_text(json.dumps({'claudeAiOauth': {'accessToken': '', 'refreshToken': ''}}))
    (tmp_path / '.claude.json').write_text(json.dumps({
        'userID': 'u', 'oauthAccount': {'accountUuid': 'uuid-X', 'emailAddress': 'x@x.com'}}))
    msgs = []
    ok = switch_ui.do_save_current(notify=lambda t, m: msgs.append((t, m)))
    assert ok is False
    assert not list(accounts.slots_dir().glob('*.bin')) if accounts.slots_dir().exists() else True
    assert any('logged in' in m.lower() or 'ready' in m.lower() for _t, m in msgs)


def test_do_switch_reports_no_usable_token(monkeypatch):
    monkeypatch.setattr(accounts, 'switch_to',
                        lambda sid: (_ for _ in ()).throw(accounts.NoUsableTokenError('A')))
    msgs = []
    ok = switch_ui.do_switch('uuid-A', notify=lambda t, m: msgs.append((t, m)))
    assert ok is False
    assert any('valid saved session' in m.lower() or 'send one prompt' in m.lower() for _t, m in msgs)
