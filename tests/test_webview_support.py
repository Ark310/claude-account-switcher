"""
WebView2 Support Tests
========================

Unit tests for WebView2 runtime detection and the headless-popup flag.
"""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from usage_monitor_for_claude import webview_support
from usage_monitor_for_claude.webview_support import (
    WEBVIEW2_DOWNLOAD_URL,
    open_download_page,
    set_popup_supported,
    webview2_available,
    webview2_version,
)


class TestWebview2Version(unittest.TestCase):
    """Tests for webview2_version() registry lookup (moved from verbose.py)."""

    def _mock_open_key(self, versions):
        """Create a mock winreg.OpenKey that returns versions for matching paths."""
        from contextlib import contextmanager

        @contextmanager
        def open_key(root, path):
            for guid, version in versions:
                if guid in path:
                    mock_key = MagicMock()
                    mock_key.__enter__ = MagicMock(return_value=mock_key)
                    mock_key.__exit__ = MagicMock(return_value=False)
                    yield mock_key
                    return
            raise OSError('key not found')

        return open_key

    def test_runtime_found(self):
        """Returns version when Runtime GUID is in registry."""
        runtime_guid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
        with patch('usage_monitor_for_claude.webview_support.winreg') as mock_winreg:
            mock_winreg.HKEY_CURRENT_USER = 0x80000001
            mock_winreg.HKEY_LOCAL_MACHINE = 0x80000002
            mock_winreg.OpenKey = self._mock_open_key([(runtime_guid, '130.0.2849.56')])
            mock_winreg.QueryValueEx = MagicMock(return_value=('130.0.2849.56', 1))
            result = webview2_version()
        self.assertEqual(result, '130.0.2849.56')

    def test_beta_channel_labeled(self):
        """Non-Runtime channels include the channel name."""
        beta_guid = '{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}'
        with patch('usage_monitor_for_claude.webview_support.winreg') as mock_winreg:
            mock_winreg.HKEY_CURRENT_USER = 0x80000001
            mock_winreg.HKEY_LOCAL_MACHINE = 0x80000002
            mock_winreg.OpenKey = self._mock_open_key([(beta_guid, '131.0.0.1')])
            mock_winreg.QueryValueEx = MagicMock(return_value=('131.0.0.1', 1))
            result = webview2_version()
        self.assertIn('Beta', result)
        self.assertIn('131.0.0.1', result)

    def test_not_found_returns_none(self):
        """Returns None (not the string 'not found') when no registry keys exist."""
        with patch('usage_monitor_for_claude.webview_support.winreg') as mock_winreg:
            mock_winreg.HKEY_CURRENT_USER = 0x80000001
            mock_winreg.HKEY_LOCAL_MACHINE = 0x80000002
            mock_winreg.OpenKey = MagicMock(side_effect=OSError)
            result = webview2_version()
        self.assertIsNone(result)

    def test_zero_version_skipped(self):
        """Version '0.0.0.0' is treated as not installed."""
        runtime_guid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
        with patch('usage_monitor_for_claude.webview_support.winreg') as mock_winreg:
            mock_winreg.HKEY_CURRENT_USER = 0x80000001
            mock_winreg.HKEY_LOCAL_MACHINE = 0x80000002
            mock_winreg.OpenKey = self._mock_open_key([(runtime_guid, '0.0.0.0')])
            mock_winreg.QueryValueEx = MagicMock(return_value=('0.0.0.0', 1))
            result = webview2_version()
        self.assertIsNone(result)


class TestWebview2Available(unittest.TestCase):
    """Tests for webview2_available()."""

    def test_true_when_version_found(self):
        """Returns True when webview2_version() finds a runtime."""
        with patch('usage_monitor_for_claude.webview_support.webview2_version', return_value='130.0.2849.56'):
            self.assertTrue(webview2_available())

    def test_false_when_no_version_and_no_env_var(self):
        """Returns False when no registry version and the env var is unset."""
        with patch('usage_monitor_for_claude.webview_support.webview2_version', return_value=None), \
             patch.dict('os.environ', {}, clear=False):
            import os
            env = {k: v for k, v in os.environ.items() if k != 'WEBVIEW2_BROWSER_EXECUTABLE_FOLDER'}
            with patch.dict('os.environ', env, clear=True):
                self.assertFalse(webview2_available())

    def test_true_when_env_var_points_at_existing_dir(self):
        """Returns True when the fixed-version-runtime env var points at a real directory."""
        self._check_env_var_dir(exists=True, expected=True)

    def test_false_when_env_var_points_at_nonexistent_dir(self):
        """Returns False when the env var is set but the directory does not exist."""
        self._check_env_var_dir(exists=False, expected=False)

    def _check_env_var_dir(self, *, exists: bool, expected: bool) -> None:
        import tempfile
        import os
        import shutil

        tmp_dir = tempfile.mkdtemp()
        try:
            target = tmp_dir if exists else os.path.join(tmp_dir, 'does-not-exist')
            with patch('usage_monitor_for_claude.webview_support.webview2_version', return_value=None), \
                 patch.dict('os.environ', {'WEBVIEW2_BROWSER_EXECUTABLE_FOLDER': target}):
                self.assertEqual(webview2_available(), expected)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


class TestSetPopupSupported(unittest.TestCase):
    """Tests for set_popup_supported()."""

    def tearDown(self):
        set_popup_supported(True)

    def test_flips_flag_to_false(self):
        """set_popup_supported(False) flips the module-level flag."""
        set_popup_supported(False)
        self.assertFalse(webview_support.popup_supported)

    def test_flips_flag_to_true(self):
        """set_popup_supported(True) flips the module-level flag back."""
        set_popup_supported(False)
        set_popup_supported(True)
        self.assertTrue(webview_support.popup_supported)


class TestOpenDownloadPage(unittest.TestCase):
    """Tests for open_download_page()."""

    def test_opens_the_download_url(self):
        """Calls webbrowser.open with the WebView2 download URL."""
        with patch('usage_monitor_for_claude.webview_support.webbrowser.open') as mock_open:
            result = open_download_page()
        mock_open.assert_called_once_with(WEBVIEW2_DOWNLOAD_URL)
        self.assertTrue(result)

    def test_returns_false_instead_of_raising(self):
        """Returns False (does not raise) when webbrowser.open raises."""
        with patch('usage_monitor_for_claude.webview_support.webbrowser.open', side_effect=RuntimeError('no browser')):
            result = open_download_page()
        self.assertFalse(result)


if __name__ == '__main__':
    unittest.main()
