# Claude Account Switcher

> 🍴 **Fork of [jens-duttke/usage-monitor-for-claude](https://github.com/jens-duttke/usage-monitor-for-claude) by Jens Duttke (MIT).** Forked at upstream `a3503e9` (v1.20.0 + 1, 2026-07-18). All upstream history and authorship is preserved below that commit.

> One-click switching between Claude accounts on a **shared Windows login**, built into the upstream tray usage monitor, with DPAPI-encrypted account slots, a Claude-is-running guard, atomic writes and automatic rollback.

![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)
![pystray](https://img.shields.io/badge/tray-pystray-informational)
![pywebview](https://img.shields.io/badge/popup-pywebview%20%2F%20WebView2-informational)
![DPAPI](https://img.shields.io/badge/crypto-Windows%20DPAPI%20(ctypes)-0078d6?logo=windows)
![Tests](https://img.shields.io/badge/tests-1085%20passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)
![Built with Claude Code](https://img.shields.io/badge/Built%20with-Claude%20Code-d97757?logo=anthropic)

<!-- showcase:banner:start -->
> 🧭 Part of **Abdul Raqeeb Khatri's portfolio**: [📂 Hub](https://github.com/Ark310/portfolio) · [🌐 Site](https://portfolio.khatris.ca) · [💼 Experience](https://github.com/Ark310/experience)
<!-- showcase:banner:end -->

## Overview

Two people shared one Windows machine *and one Windows login*, each with their own Claude subscription. Whoever sat down used whoever was logged in, so one person's limits were drained, and switching meant `/logout` plus a browser `/login` every time. They also wanted to keep working in the **same projects** with the same `CLAUDE.md` instructions, so separate config directories were out.

Upstream *Usage Monitor for Claude* already knew which account was active and showed its live usage from the tray. This fork adds the missing piece: **save each account once, then switch with one click**, offline, without touching projects, history, instructions or MCP config.

<!-- showcase:why-impact:start -->
## 💡 Why I Built It

Two people shared one Windows login, each with their own Claude subscription. Whoever sat down drained the other's limits, and switching meant logging out and back in every time.

## 📈 Impact

- Save each account once, then switch from the tray with one click, offline, without touching projects, history or instructions.
- Credentials are encrypted with Windows DPAPI, and every switch is guarded with backup and rollback.
- Built in one session with spec → plan → TDD; 66 new tests on top of the upstream suite.

`1 click to switch` · `66 new tests` · `1,085 tests total`
<!-- showcase:why-impact:end -->

## What this fork adds

| Area | Change |
|------|--------|
| `crypto.py` (new) | DPAPI `CryptProtectData` / `CryptUnprotectData` via `ctypes`, current-user scope. No new pip dependencies. |
| `guard.py` (new) | Refuses to switch while `claude.exe` runs (Toolhelp32 process snapshot); atomic temp-file + `os.replace` writes; encrypted pre-switch **backup / all-or-nothing restore**. |
| `accounts.py` (new) | Encrypted slot store under `%LOCALAPPDATA%\ClaudeAccountSwitcher\`, snapshot of the current account, active-slot detection, and a **guarded switch**: re-snapshot the outgoing account → back up → write `.credentials.json` wholesale + surgically swap only `oauthAccount`/`userID` in `.claude.json` → verify → roll back on any failure. Keeps the 10 newest backups. |
| OAuth refresh on switch | Access tokens are ephemeral, so a slot saved with an empty or expired one produced a dead switch. The switch now **mints a fresh access token from the stored refresh token** and persists it. |
| `switch_ui.py` + `app.py` | Tray **Accounts** submenu (● marks the active one, Switch / Save current as slot), with exception guards on the pystray message-pump thread, since an uncaught raise there kills the tray. |
| `popup_view.py` + popup HTML/CSS/JS | Accounts section in the popup with Switch / Save buttons and surfaced error messages. |
| `webview_support.py` | **Headless-popup mode for Windows Server**: detects a missing WebView2 runtime, keeps the tray fully usable, shows "Popup unavailable", and offers an *Install WebView2 Runtime…* menu item (fixed-version runtime folder also supported). |
| Tests | 9 new test modules (66 tests), plus a `conftest.py` that isolates the suite from the real `~/.claude` credentials and the network. |
| Docs | Design spec and 8-task TDD implementation plan in `docs/superpowers/`, and the user guide ([docs/USER_GUIDE.md](docs/USER_GUIDE.md)) with switcher setup, safety model, a manual two-account checklist and Windows Server notes. |

Everything else (usage polling, tray icon rendering, popup, 13 locales, settings, event commands) is upstream's work. See the [upstream README](https://github.com/jens-duttke/usage-monitor-for-claude#readme) and [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Architecture

```
 tray menu / popup ──► switch_ui.py ──► accounts.switch_to(slot)
                                            │
            ┌───────────── guard.py ────────┼───────────────────────────┐
            │ claude.exe running? → refuse  │ backup (DPAPI) → atomic write │
            └───────────────────────────────┼───────────────────────────┘
                                            ▼
      ~/.claude/.credentials.json  (replaced wholesale, fresh access token minted)
      ~/.claude.json               (only oauthAccount + userID swapped)
                                            │ verify ─ fail → restore all backups
                                            ▼
                    upstream cache/api ─► tray icon + popup show the new account's usage
```

## Getting Started

```powershell
git clone https://github.com/Ark310/claude-account-switcher.git
cd claude-account-switcher
python -m venv .venv; .\.venv\Scripts\activate
pip install -r requirements.txt pytest
python -m usage_monitor_for_claude          # run from source
python -m pytest                             # 1085 tests
python build.py                              # PyInstaller → dist\UsageMonitorForClaude.exe
```

One-time account setup: log in to Claude Code as account 1, open **Accounts → Save current as slot**, then `/logout` and `/login` as account 2 and save again. After that, close Claude Code and switch from the tray or popup.

## Configuration

Upstream settings are unchanged (`usage-monitor-settings.json`, see [docs/configuration.md](docs/configuration.md)). The switcher needs no configuration: slots and backups live in `%LOCALAPPDATA%\ClaudeAccountSwitcher\{slots,backups}`, DPAPI-encrypted to the Windows user. Set `WEBVIEW2_BROWSER_EXECUTABLE_FOLDER` to use a fixed-version WebView2 runtime on servers.

> **Security model:** DPAPI protects slots from *other* Windows users, malware and disk or backup theft. It does **not** separate two people who share the *same* Windows login, because they can decrypt each other's slots by design. This is a convenience tool for people who already trust each other with the machine.

## Project Journey

- **2026-07-21**: the problem statement (a shared login, drained limits, repeated logout/login). The first question was how the tray monitor the user was already running was built, so the fork could mirror that architecture.
- **2026-07-22 09:56–10:19**: design spec, then an 8-task implementation plan, then upstream vendored at its latest commit (`a3503e9`) with its `.claude/` dev config removed.
- **10:23–14:52**: subagent-driven TDD, one module per task (crypto → process guard → atomic write/backup → slot store → guarded switch → tray menu → popup → docs), each followed by review-driven `fix:` commits (Toolhelp32 `restype` bug, torn rollback, malformed `.claude.json`, tray-thread crashes, corrupt slots, self-switch).
- **16:01**: the original upstream exe couldn't open its popup on the user's Windows Server (no WebView2), so the headless-popup mode was added.
- **19:29–20:00**: a real two-account test turned up an OAuth error after switching. Root cause: a slot saved with an empty access token. The fix mints a fresh token from the refresh token, and the suite was hardened so no test can read real credentials or hit the network.
- Upstream separately shipped multi-instance support (`--config-dir`, one monitor per account) around the same time. That *monitors* several accounts side by side. This fork *switches* the single shared `~/.claude` between accounts.

## 🤖 Built with AI

- Built with **Claude Code** (Opus, 1M context) in **1 session** (2026-07-21 → 07-22, about 12 substantive prompts), using the superpowers workflow: brainstorm → spec → plan → subagent-driven TDD → whole-branch review.
- **23** fork commits on top of upstream (22 from the original repo plus the replayed `.claude/` removal). All carry a `Co-Authored-By: Claude` trailer (10 had one in the original history).
- About **750 lines** of new application code in 6 modules; **+3,635 / −817** lines across 43 files versus the fork point, including docs.
- Tests: **1085 passed** (upstream suite + 66 new) on this tree with Python 3.14.

## License

MIT, see [LICENSE](LICENSE). Upstream copyright © 2026 Jens Duttke is retained; the account-switching layer is © 2026 Abdul Raqeeb Khatri under the same licence. See also [NOTICE.md](NOTICE.md).

<!-- showcase:footer:start -->
---

<p align="center"><a href="https://github.com/Ark310/portfolio">← Back to the portfolio hub</a> · <a href="https://portfolio.khatris.ca">Interactive site</a> · <a href="https://github.com/Ark310/experience">Experience</a></p>

**Related projects:** [Knowledge Base Assistant](https://github.com/Ark310/knowledge-base-assistant) · [BLNS: Sanctions Screening R&D](https://github.com/Ark310/blns-sanctions-screening-rag) · [Local LLM Setup](https://github.com/Ark310/local-llm-setup)
<!-- showcase:footer:end -->

## Author

**Abdul Raqeeb Khatri** ([@Ark310](https://github.com/Ark310)), fork author. Original app by **[Jens Duttke](https://github.com/jens-duttke)**.
