"""
WebView2 Support
=================

WebView2 runtime detection. The popup needs Microsoft's WebView2 runtime;
the tray and account switching do not. On machines without it (typically
Windows Server) the app runs in headless-popup mode: the popup action is
disabled while the tray, usage monitoring, and account switching keep
working normally.
"""
from __future__ import annotations

import os
import webbrowser
import winreg
from pathlib import Path

__all__ = [
    'WEBVIEW2_DOWNLOAD_URL', 'open_download_page', 'popup_supported',
    'set_popup_supported', 'webview2_available', 'webview2_version',
]

# WebView2 registry GUIDs (runtime, beta, dev, canary)
_WEBVIEW2_GUIDS = [
    ('{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'Runtime'),
    ('{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}', 'Beta'),
    ('{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}', 'Developer'),
    ('{65C35B14-6C1D-4122-AC46-7148CC9D6497}', 'Canary'),
]

WEBVIEW2_DOWNLOAD_URL = 'https://developer.microsoft.com/en-us/microsoft-edge/webview2/'

# Set once at startup (see __main__) from webview2_available(); read by
# app.py to decide whether the popup action/menu item is enabled. A plain
# module-level flag is enough - the value is fixed for the process lifetime.
popup_supported: bool = True


def webview2_version() -> str | None:
    """Read the installed WebView2 runtime version from the registry.

    Checks the Evergreen Runtime GUID first, then Beta/Dev/Canary, across
    both HKCU and HKLM (and the WOW6432Node redirect for 32-bit views).

    Returns
    -------
    str or None
        The version string (with a channel suffix for non-Runtime
        channels, e.g. ``'131.0.0.1 (Beta)'``), or None if no channel is
        installed.
    """
    for guid, channel in _WEBVIEW2_GUIDS:
        for root_key in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for sub_path in (
                rf'SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}',
                rf'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}',
            ):
                try:
                    with winreg.OpenKey(root_key, sub_path) as key:
                        build, _ = winreg.QueryValueEx(key, 'pv')
                        if build and build != '0.0.0.0':
                            suffix = f' ({channel})' if channel != 'Runtime' else ''
                            return f'{build}{suffix}'
                except OSError:
                    pass

    return None


def webview2_available() -> bool:
    """Return whether a WebView2 runtime is usable for the popup.

    True when the registry probe finds an installed channel, or when
    ``WEBVIEW2_BROWSER_EXECUTABLE_FOLDER`` is set and points at an existing
    directory. That environment variable is Microsoft's fixed-version
    runtime mechanism - the WebView2 loader honors it independent of the
    registry, so a fixed-version runtime folder shipped beside the exe on
    a fully offline server counts as available even though nothing is
    registered.
    """
    if webview2_version() is not None:
        return True

    fixed_folder = os.environ.get('WEBVIEW2_BROWSER_EXECUTABLE_FOLDER')
    return bool(fixed_folder) and Path(fixed_folder).is_dir()


def set_popup_supported(value: bool) -> None:
    """Set the module-level popup-supported flag."""
    global popup_supported
    popup_supported = value


def open_download_page() -> bool:
    """Open the WebView2 download page in the user's default browser.

    User-initiated navigation triggered from the "Install WebView2
    Runtime..." menu item - the app itself makes no network request.

    Returns
    -------
    bool
        True if the browser launch was attempted without raising, False
        if ``webbrowser.open`` raised (never propagated to the caller,
        e.g. the tray thread).
    """
    try:
        webbrowser.open(WEBVIEW2_DOWNLOAD_URL)
        return True
    except Exception:
        return False
