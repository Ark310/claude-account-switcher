"""Global test isolation.

Two safety nets that apply to EVERY test, because the account-switcher can
touch real credentials and a live OAuth endpoint:

1. ``api.requests.post`` is blocked, so no test can reach the real OAuth token
   endpoint. This is the essential guard: without a successful refresh, the
   code never mints a token and therefore never writes credentials - so a real
   ``.credentials.json`` can be read in-process but can never be overwritten,
   and a real refresh token can never leave the machine. Only POST is blocked;
   the usage/profile GETs the upstream tests mock in their own way are
   untouched. A test that exercises the refresh HTTP path monkeypatches
   ``api.requests.post`` back, which overrides this.
2. ``CLAUDE_SWITCHER_DATA_DIR`` is forced to a per-test temp dir, so no test
   can write the developer's real encrypted slot store. (``CLAUDE_CONFIG_DIR``
   is deliberately NOT forced here: setting it changes app construction
   behavior - e.g. the multi-account tooltip prefix - which upstream tests
   assert against. Our own tests that need it set it themselves via
   ``monkeypatch.setenv``.)
"""
import pytest

from usage_monitor_for_claude import api


@pytest.fixture(autouse=True)
def _block_oauth_network(monkeypatch):
    def _blocked(*args, **kwargs):
        raise AssertionError(
            "Real network POST blocked in tests. Monkeypatch api.requests.post "
            "if this test intends to exercise the OAuth refresh HTTP path.")
    monkeypatch.setattr(api.requests, "post", _blocked)


@pytest.fixture(autouse=True)
def _isolate_switcher_data(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_SWITCHER_DATA_DIR", str(tmp_path / "_switcher_data"))
