# Usage Monitor for Claude

[![Feature Ideas](https://img.shields.io/badge/Feature_Ideas-Vote_%26_Discuss-blue?style=for-the-badge&logo=github)](https://github.com/jens-duttke/usage-monitor-for-claude/discussions/categories/ideas)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-ff69b4?style=for-the-badge&logo=github)](https://github.com/sponsors/jens-duttke)

**Monitor your Claude rate limits in real time - right from your Windows system tray.**

A native Windows tray app that shows your Claude usage at a glance - lightweight, portable, and fully auditable. Rate limits are shared across claude.ai, Claude Code, Claude Code Cowork, and IDE extensions for VS Code and JetBrains - always know how much of your session and weekly limits (Sonnet, Opus, Fable, Cowork, and any future quota types) you have left.

![Detail popup showing account info and usage bars](../screenshot.png)

> [!TIP]
> **Companion tool: [Agent Monitor for Claude](https://github.com/jens-duttke/agent-monitor-for-claude)**
>
> Usage Monitor for Claude tells you *how much* of your rate limits you have left. Its companion tool, [**Agent Monitor for Claude**](https://github.com/jens-duttke/agent-monitor-for-claude), tells you *what your agents are actually doing* - a live overview of every running Claude Code agent across all your projects: which ones are working, waiting for your input, blocked, finished, or errored, refreshed every few seconds. Agents are grouped by project with the ones that need attention floated to the top, each with its estimated cost, token breakdown, model, and host - and one click brings any agent's window to the foreground. If you run more than one agent at a time, it turns "which window was that again?" into a glance at the tray.
>
> You can even [launch it with a double-click on the tray icon](event-commands.md#launch-agent-monitor-for-claude-on-double-click).

## Features

- **Portable** - single EXE (~12.5 MB), no installation, no Electron, no runtime required. Download, place anywhere, run. To uninstall, delete the file
- **Zero configuration** - authenticates through your existing Claude Code login, no API key or manual token entry needed
- **Live tray icon** with two [configurable](configuration.md#tray-icon-bars) progress bars (session + weekly by default), [configurable tooltip](configuration.md#tooltip-fields), percentage display, and theme-aware colors for light and dark taskbars
- **Detail popup** (left-click) showing account info, dynamically detected usage bars for all active quota types (Session, Weekly, Sonnet, Opus, Fable, Cowork, and any new quotas Anthropic adds) with [configurable field selection](configuration.md#popup-fields), extra usage, reset countdowns, and a stale-data indicator when values may be outdated; pin it open and move it while pinned to keep usage details visible during long sessions, and [configure a compact pinned view](configuration.md#compact-pinned-view) that hides the sections and bars you do not need. Reset times follow your Windows 24-hour or 12-hour clock format automatically
- **Claude Code versions** - the popup shows which version is installed in each environment (native CLI, VS Code, Cursor, Windsurf), making it easy to spot when your IDE extension is ahead of or behind the CLI. Run Claude Code somewhere the app cannot see it, such as WSL? Add it with the [`cli_command`](configuration.md#claude-cli-command) setting and its version is listed alongside the rest
- **Smart alerts** - configurable threshold notifications per quota type, with time-aware mode that only alerts when usage outpaces elapsed time. Reset notifications when a nearly exhausted quota refills
- **[Event commands](event-commands.md)** - run a custom shell command when a quota resets, a usage threshold is crossed, the app starts up, or you double-click the tray icon. Send push notifications to your phone, resume an AI agent, start a fresh 5-hour session automatically, play an alert sound, launch a companion tool like [Agent Monitor for Claude](https://github.com/jens-duttke/agent-monitor-for-claude) on double-click, or trigger any custom workflow
- **Time marker** on each bar showing elapsed time in the current period - in the detail popup and on the tray icon bars - so you can instantly see whether your usage is ahead of or behind the clock; bars that outpace the clock turn red, in the popup and tray alike
- **Automatic token refresh** - when the OAuth session expires, runs `claude update` in the background to renew the token without user intervention. If a CLI update is installed, shows a notification (which you can turn off via the `notify_claude_update` setting)
- **Adaptive polling** - speeds up during active usage, pauses when the computer is idle or locked, aligns to imminent quota resets, and backs off on rate-limit errors. Switching your Claude account refreshes the tray immediately, so it never lingers on the previous account's usage
- **Multi-account** - monitor several Claude accounts side by side: launch one instance per account with `--config-dir="<path>"` pointing at each account's Claude config directory. Each tray icon shows its account's usage, with a `[dir-name]` tooltip prefix, per-instance settings, and its own autostart entry
- **13 languages** (English, German, French, Spanish, Portuguese, Italian, Japanese, Korean, Hindi, Indonesian, Chinese Simplified, Chinese Traditional, Ukrainian) - auto-detected from your Windows display language, with optional manual override via the `language` setting
- **[Customizable](configuration.md)** - optionally override polling intervals, colors, alert thresholds, and more via a JSON settings file

---

## Security & Transparency

This tool handles your Claude Code OAuth token, so you should be able to verify it is safe. The codebase is deliberately structured for easy auditing:

- **Single network destination** - communicates exclusively with `api.anthropic.com`, no other hosts
- **Credentials stay local** - the OAuth token is used only in HTTP Authorization headers, never logged, stored elsewhere, or transmitted to third parties
- **Read-only by default** - the core usage monitor never writes files to disk; the optional Account Switcher (see below) is the sole exception, writing only its own encrypted slot/backup files
- **No dynamic code execution** - no `eval()`, `exec()`, `compile()`, or dynamic imports
- **No obfuscation** - no encoded strings, no hidden URLs, no minified logic
- **Modular architecture** - small, focused modules with security-critical code (credentials, API calls) isolated in a single file ([`api.py`](../usage_monitor_for_claude/api.py))
- **Minimal runtime dependencies** - only four well-known packages: [requests](https://pypi.org/project/requests/), [Pillow](https://pypi.org/project/pillow/), [pystray](https://pypi.org/project/pystray/), [pywebview](https://pypi.org/project/pywebview/)

---

## Requirements

- **Windows 10 or Windows 11** (64-bit)
- **[Claude Code](https://docs.anthropic.com/en/docs/claude-code)** installed and logged in (CLI, VS Code extension, or JetBrains plugin - any variant works). The app reads the OAuth token that Claude Code stores locally (`~/.claude/.credentials.json`). If you have `CLAUDE_CONFIG_DIR` set, the app uses that directory instead, and the `--config-dir="<path>"` command-line parameter overrides both - useful to run one instance per Claude account (log each extra account in via Claude Code with `CLAUDE_CONFIG_DIR` pointing to its own directory first).

> [!TIP]
> If the token expires, the app automatically runs `claude update` to refresh it. If the token is missing entirely, the app shows a notification and a "!" icon - log in to Claude Code and the monitor picks it up automatically.

---

## Quick Start

**No Python required.** Download the latest [**UsageMonitorForClaude.exe**](https://github.com/jens-duttke/usage-monitor-for-claude/releases/latest), place it wherever you like, and run it. To remove, disable "Start with Windows" in the context menu first (if enabled), then delete the file.

---

## How to Use

| Action | What happens |
|---|---|
| **Hover** over the tray icon | Tooltip shows 5h and 7d usage percentages with reset times |
| **Left-click** the tray icon | Opens the detail popup with account info and all usage bars |
| **Double-click** the tray icon | Runs the [`on_double_click_command`](event-commands.md) if configured (e.g. launch [Agent Monitor for Claude](https://github.com/jens-duttke/agent-monitor-for-claude)); otherwise does nothing |
| **Right-click** the tray icon | Context menu: open popup, autostart toggle, test event commands, restart, GitHub link, or quit |
| **Escape** or click outside | Closes the detail popup |

### Tray icon not visible?

Windows may hide new tray icons by default. To keep the icon always visible:

1. Right-click the **taskbar** → **Taskbar settings**
2. Expand **Other system tray icons** (Win 11) or **Select which icons appear on the taskbar** (Win 10)
3. Toggle **UsageMonitorForClaude** to **On**

### Reading the progress bars

Each bar in the detail popup has up to four visual elements:

1. **Blue fill** - how much of the limit you have used
2. **Time dividers** - subtle gaps splitting the session bar into equal hour sections and marking local midnights on the weekly bars, visually grouping usage into hour and day segments
3. **White vertical line** - how much *time* has passed in the current period. The fill turns **red** when it passes this marker, warning that you may hit the limit before the period resets.
4. **Reset text** - when the limit resets, shown as a countdown with clock time

---

## Configuration

All settings work out of the box - no configuration file is needed. To customize behavior, create a file called `usage-monitor-settings.json` with only the keys you want to change:

```json
{
  "poll_interval": 180,
  "bar_fg": "#00cc66",
  "bar_fg_warn": "#ff6600"
}
```

The app searches for this file in these locations (first match wins):

1. **`$CLAUDE_CONFIG_DIR/usage-monitor-settings.json`** (when a custom config directory is set via `--config-dir` or `CLAUDE_CONFIG_DIR`) - so each instance can have its own settings
2. **Next to the EXE** (or project root when running from source)
3. **`~/.claude/usage-monitor-settings.json`**

The app never creates or modifies this file. See [Configuration](configuration.md) for all available settings (alert thresholds, polling intervals, colors, language, and more).

---

## Account Switcher

Switch between two (or more) Claude accounts on the same Windows login without running `/logout` and `/login` in Claude Code every time - useful if you juggle a personal and a work account, or several work accounts, on one machine. The tray icon and popup always show usage for whichever account is currently active.

### One-time setup

1. Log in to Claude Code normally as account 1.
2. Right-click the tray icon → **Accounts** → **Save current as slot** (or, in the popup, open the **Accounts** section → **Save current as slot**).
3. In Claude Code, run `/logout`, then `/login` again as account 2.
4. **Save current as slot** again - account 2 is now stored as its own slot.

After that, switching between the saved accounts is instant and works entirely offline.

### Switching

- Right-click the tray icon → **Accounts** → click an account's name, or use the **Switch** button next to it in the popup's Accounts section.
- The active account is marked with a "●" in the tray menu and labeled "active" in the popup.
- **Claude Code must be closed first.** If `claude.exe` is running, the switch is refused with a "Claude Code is running. Close it first." notification, so a switch never touches files Claude Code has open.

### What does and doesn't change

- A switch only swaps the account **identity** - `.credentials.json` is replaced wholesale with the slot's stored OAuth object, and only the `oauthAccount`/`userID` fields in `.claude.json` are replaced.
- **Projects, conversation history, and instructions (CLAUDE.md, settings, MCP config, etc.) are shared across accounts and untouched by a switch** - Claude Code keeps reading from the same `~/.claude` config directory, just authenticated as a different account afterwards.
- The tray icon and popup refresh immediately to show the newly active account's usage.

### Storage & safety

- Saved slots and pre-switch backups live under `%LOCALAPPDATA%\ClaudeAccountSwitcher\` (`slots\` and `backups\`), each file DPAPI-encrypted (`CryptProtectData`, current-user scope) to your Windows user account. This protects your saved tokens from other Windows accounts, malware, and disk/backup theft - but **not** from the person you share this Windows login with: they sign in as the same Windows user and can decrypt the same files. The switcher is a convenience tool for people who already trust each other with the shared machine, not a wall between them.
- A switch re-snapshots the outgoing account first (so a token Claude Code silently refreshed is not lost), creates an encrypted backup, writes the new credentials atomically, then verifies the result - any failure rolls back automatically to the pre-switch state. The 10 most recent backups are kept.
- This is the only feature in Usage Monitor for Claude that writes to disk - everything else described under Security & Transparency above remains read-only. All writes made by the switcher stay local to your machine and are encrypted the same way as slots.
- If a saved account's session has fully expired, switching to it is refused with a message asking you to log in to it once more in Claude Code and re-save the slot.

### Manual verification checklist

This flow needs two real Claude accounts and a live GUI, so it isn't covered by the automated test suite. Run through it once yourself after building:

- [ ] Logged in as account 1, run the exe - tray icon appears, popup shows account 1's info and usage.
- [ ] Tray or popup → **Save current as slot**.
- [ ] In Claude Code: `/logout`, `/login` as account 2. **Save current as slot** again.
- [ ] Close all Claude Code windows, then use the tray/popup to **Switch** to account 1.
- [ ] Open Claude Code - confirm it is account 1, and a previously-open project's history/instructions are intact.
- [ ] Confirm the tray/popup usage gauge now reflects account 1.
- [ ] With Claude Code open, attempt a switch - confirm it is refused with the "Claude Code is running. Close it first." notification.

### Windows Server

The popup renders via Microsoft's WebView2 runtime, which typically isn't installed on Windows Server. The exe still copy-and-runs there: tray icon, usage tooltip, and account switching all work immediately - they're pure win32/pystray and need no web engine. Only the popup window is affected, and it degrades gracefully:

- Left-click / double-click / the "Show popup" menu item show a "Popup unavailable" notification instead of failing silently or crashing the app.
- Right-click the tray icon for every function (switch accounts, save a slot, restart, quit) - none of it needs the popup.
- The menu gains an **"Install WebView2 Runtime..."** item (only shown while the popup is unavailable) that opens the official download page.
- `--verbose` prints a `WebView2` row under **Runtimes** for diagnosis either way.

**One-time enable** (needs an internet connection or an admin doing the install once):

```
winget install Microsoft.EdgeWebView2Runtime
```

or grab the Evergreen Bootstrapper from the [official WebView2 page](https://developer.microsoft.com/en-us/microsoft-edge/webview2/). The popup activates automatically the next time the app starts - no reinstall or reconfiguration needed.

**Fully-offline alternative** (no installs allowed on the server): download Microsoft's **fixed-version** WebView2 runtime from the same page, copy that folder onto the server, and point the app at it with the `WEBVIEW2_BROWSER_EXECUTABLE_FOLDER` environment variable (either set as a system environment variable, or via a small wrapper `.cmd` that sets it and then launches the exe):

```bat
set WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=C:\WebView2Runtime\138.0.3351.65
UsageMonitorForClaude.exe
```

The app treats WebView2 as available whenever that folder exists, regardless of what's in the registry, and the popup uses the runtime from that folder. The fixed-version folder is version-pinned and roughly 250 MB, so it needs to be refreshed manually when you want a newer WebView2 build.

---

## Building from Source

<details>
<summary>For developers who want to build the EXE themselves</summary>

### Prerequisites

- Python 3.10+
- pip

### Setup

```bash
git clone https://github.com/jens-duttke/usage-monitor-for-claude.git
cd usage-monitor-for-claude
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Run

```bash
python -m usage_monitor_for_claude
```

### Build EXE

```bash
python build.py
```

Produces `dist/UsageMonitorForClaude.exe` (~12.5 MB), a single-file executable that bundles Python and all dependencies.

### Popup UI Development

The popup UI lives in [`usage_monitor_for_claude/popup/`](../usage_monitor_for_claude/popup/) as separate HTML, CSS, and JS files. To preview and iterate on the UI without running the full app:

```bash
start http://localhost:8080/usage_monitor_for_claude/popup/dev.html && python -m http.server 8080
```

This starts a local server and opens the dev preview in your default browser. Use the buttons to switch between data presets (full, minimal, error, loading) and the language dropdown to preview every locale (so you can spot strings that overflow the popup width). Test CSS/JS changes with instant feedback.

### Create a Release

1. Update dependencies: `pip install --upgrade -r requirements.txt`
2. Update `__version__` in [`usage_monitor_for_claude/__init__.py`](../usage_monitor_for_claude/__init__.py) and the version in [`version_info.py`](../version_info.py) (`filevers`, `prodvers`, `FileVersion`, `ProductVersion`)
3. Update `_FALLBACK_USER_AGENT` in [`usage_monitor_for_claude/api.py`](../usage_monitor_for_claude/api.py) to the current Claude Code version
4. In [`CHANGELOG.md`](../CHANGELOG.md), rename `## [Unreleased]` to `## [1.x.x] - YYYY-MM-DD` and add a fresh empty `## [Unreleased]` section above it
5. Run the test suite: `python -m unittest discover -s tests`
6. Smoke test: `python -m usage_monitor_for_claude` - verify tray icon, popup, and settings
7. Build the EXE with `python build.py`
8. Smoke test: `dist\UsageMonitorForClaude.exe` - verify tray icon, popup, and settings
9. Stage the changes from steps 2 to 4
10. Commit, tag, push, and publish:

   ```bash
   git commit -m "Release v1.x.x"
   git tag v1.x.x
   git push origin main v1.x.x
   gh release create v1.x.x dist/UsageMonitorForClaude.exe --title "v1.x.x" --notes "<release notes from CHANGELOG.md, followed by a [README for this version](https://github.com/jens-duttke/usage-monitor-for-claude/blob/v1.x.x/README.md) link>"
   ```

</details>

---

## Contributing

Contributions are welcome - whether it's bug reports, feature ideas, or pull requests. [Open an issue](https://github.com/jens-duttke/usage-monitor-for-claude/issues) to report bugs or ask questions. For feature ideas, browse and vote on existing proposals or submit your own in [Ideas](https://github.com/jens-duttke/usage-monitor-for-claude/discussions/categories/ideas).

<details>
<summary>For developers who want to contribute to the project</summary>

This project is developed with [Claude Code](https://docs.anthropic.com/en/docs/claude-code). The [`.claude/CLAUDE.md`](https://github.com/jens-duttke/usage-monitor-for-claude/blob/main/.claude/CLAUDE.md) file contains all project conventions, coding standards, and architectural guidelines - Claude Code applies these automatically during development.

### Workflow

1. Read `.claude/CLAUDE.md` to understand the project conventions
2. Implement your changes with Claude Code - it will follow the guidelines automatically
3. Before committing, run the `/review` slash command to perform a systematic quality review of all staged changes (code, tests, documentation)
4. Stage remaining fixes if any, then run `/commit-message` to generate a properly formatted commit message

### Adding features

New features should follow the existing architecture. Key points from the guidelines:

- Security-critical code (credentials, API calls) stays isolated in [`api.py`](../usage_monitor_for_claude/api.py)
- All user-facing changes need updates in [`CHANGELOG.md`](../CHANGELOG.md), [`README.md`](../README.md), and [`docs/configuration.md`](configuration.md) where applicable
- Tests are required - run `python -m unittest discover -s tests` before committing
- The app is read-only and must never write files to disk

</details>

---

## License

MIT

---

## Disclaimer

This is an independent, community-built project. It is **not** created, endorsed, or officially supported by [Anthropic](https://www.anthropic.com/). "Claude" and "Anthropic" are trademarks of Anthropic, PBC. Use of these names is solely for descriptive purposes to indicate compatibility.
