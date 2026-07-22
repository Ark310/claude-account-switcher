# Claude Account Switcher + Usage Monitor — Design

- **Date:** 2026-07-22
- **Status:** Approved design, pre-implementation
- **Author:** Abdul (with Claude Code)

## 1. Goal

A Windows system-tray app for a **shared computer with one Windows login**, used by two
people who each have their own Claude account. It:

1. Shows **which Claude account is currently connected**, plus live usage (utilization %,
   reset countdown, per-model limits).
2. Offers a **one-click switch** between the two accounts — instant and offline after a
   one-time setup — so whoever is at the machine consumes their own limits.

Switching must **never touch project files, conversation history, `CLAUDE.md`
instructions, settings, or MCP config** — only the account identity swaps. This lets the
colleague, switched to their own account, continue the other person's projects with the
original instructions intact.

## 2. Context & constraints

- **One shared Windows login.** There is therefore no OS-level wall between the two users;
  they can already read each other's files. "Secure" here means *no corruption and no
  token loss during a switch*, plus at-rest protection against external threats (other
  Windows users, malware, disk/backup theft) — not hiding tokens from each other.
- **Projects are shared and stay shared.** Claude Code keys project history/settings by
  project path inside `~/.claude.json`, not by account, so they remain available across a
  switch by design.
- **A switch is a between-sessions action.** A running `claude.exe` holds auth in memory
  and periodically refreshes and rewrites `.credentials.json`. Swapping files under a live
  session would clobber the swap or corrupt state. The tool must refuse to switch while
  Claude Code is running.

## 3. How Claude Code authentication works (verified on this machine)

Two files hold identity:

1. **`~/.claude/.credentials.json`** (plaintext JSON on Windows; macOS uses Keychain). The
   actual secret. Shape:
   ```
   { "claudeAiOauth": {
       accessToken, refreshToken, expiresAt,
       refreshTokenExpiresAt, scopes,
       subscriptionType, rateLimitTier } }
   ```
   `accessToken` expires in hours; `refreshToken` is long-lived. Claude Code refreshes the
   access token itself on launch/use.

2. **`~/.claude.json`** (~60 KB). Contains an `oauthAccount` block
   (`accountUuid`, `emailAddress`, `organizationUuid`, `displayName`, …) and a top-level
   `userID`, **plus** all project history, settings, MCP config, onboarding flags.

**A "switch" = replace `.credentials.json` wholesale + surgically replace only the
`oauthAccount` and `userID` keys in `.claude.json`.** Everything else in `.claude.json`
is preserved byte-for-byte.

**Live usage source:** `GET https://api.anthropic.com/api/oauth/usage` with headers
`Authorization: Bearer <accessToken>`, `anthropic-beta: oauth-2025-04-20`,
`User-Agent: claude-code/<version>`. Response yields `utilization` (%), `resets_at`, and
per-model limits (e.g. `seven_day_fable`). This is exactly how the upstream monitor works.

## 4. Foundation: fork & extend

Fork the MIT-licensed **`jens-duttke/usage-monitor-for-claude`** and add a switching layer
rather than rebuilding its working tray/popup/usage/i18n/autostart plumbing.

**Stack (inherited, unchanged):** Python · `pystray` (tray icon) · `Pillow` (icon render)
· `pywebview` (HTML/CSS/JS popup) · `requests` (HTTP) · **PyInstaller** → single portable
`.exe`.

**Upstream security model we keep:** all credential + network code isolated in `api.py`
for auditability; talks only to `api.anthropic.com`.

### Module map (upstream reused; **★ = new**)

```
usage_monitor_for_claude/
├── app.py            orchestration + tray wiring        (extend)
├── api.py            read creds + GET /api/oauth/usage  (reuse, isolated)
├── tray_icon.py      icon: active account + usage gauge (extend: active-account label)
├── popup.py/popup/   panel: usage + account list        (extend: slot list + Switch)
├── settings.py, cache.py, i18n.py, autostart.py,
│   single_instance.py, idle.py, ...                     (reuse)
│
├── accounts.py   ★  slot store: list / snapshot / switch / active-detection
├── crypto.py     ★  DPAPI encrypt/decrypt (ctypes → Crypt32, no dependency)
└── guard.py      ★  safety: is claude.exe running? atomic write + backup + rollback
```

## 5. Data model & storage

App data lives **outside `.claude`** so Claude Code never touches it:
`%LOCALAPPDATA%\ClaudeAccountSwitcher\`

```
ClaudeAccountSwitcher/
├── slots/<id>.bin      one DPAPI-encrypted blob per account
├── settings.json       poll interval, active slot id, language, autostart
└── backups/            timestamped, DPAPI-encrypted (contain tokens)
```

**Decrypted slot contents (only what is needed):**
```
{
  id, label, email, accountUuid, capturedAt,
  credentials: { ...claudeAiOauth... },       // full object from .credentials.json
  identity:    { oauthAccount: {...}, userID } // from .claude.json
}
```

## 6. Operations

### 6.1 Snapshot — "Save current as slot"
1. Read `.credentials.json` → `claudeAiOauth`.
2. Read `.claude.json` → `oauthAccount` + `userID`.
3. Label from `oauthAccount.emailAddress` / `displayName`.
4. Encrypt (DPAPI) and write `slots/<id>.bin`.
5. If a slot with the same `accountUuid` exists, update it in place.

### 6.2 Switch — guarded, atomic
```
User clicks "Switch to <slot>"
  │
  ├─ guard: any claude.exe running?  ── yes ─► refuse + toast "Close Claude Code first"
  │                                             (cannot swap under a live session)
  │  no
  ├─ 1. re-snapshot CURRENT account into its slot   (captures any token CC refreshed —
  │       (creds + oauthAccount/userID), encrypt      never lose a fresh token)
  ├─ 2. encrypted backup of .credentials.json + .claude.json   (rollback point)
  ├─ 3. atomic write:
  │       • .credentials.json = { claudeAiOauth: slot.credentials }   (temp → os.replace)
  │       • .claude.json: replace ONLY oauthAccount + userID keys      (temp → os.replace)
  │         (all other keys preserved byte-for-byte)
  ├─ 4. verify: re-read; confirm oauthAccount.accountUuid == target; JSON parses
  │       └─ on failure ─► auto-rollback from backup, toast the error
  └─ 5. refresh tray + usage for the now-active account
```

### 6.3 Active-slot detection
Active = the slot whose `identity.oauthAccount.accountUuid` equals the current
`.claude.json` `oauthAccount.accountUuid`. Drives the ● indicator.

## 7. Monitor behavior

- Poll `GET /api/oauth/usage` for the **active** account every 60 s (configurable).
- Tray: utilization gauge + reset countdown; tooltip = `email · utilization% · resets-in`.
- Popup: active-account card with per-model bars.
- Inactive account usage: best-effort using its stored token; if expired (401) show "—"
  or last cached value. Not critical.
- After a switch, the same poll automatically reflects the new account (no special-casing).
- All network/credential access stays inside `api.py`.

## 8. UX

- **Tray icon:** active-account initials + usage ring. Tooltip: `email · util% · resets-in`.
- **Left-click → pywebview panel:** active-account card (email, tier, gauge, per-model
  bars) · slot list with ●/○ and a **Switch** button each · "Save current as new slot" ·
  settings (poll interval, language, autostart).
- **Right-click → native pystray menu:** quick-switch submenu, Refresh, Open panel, Quit.
- **First run (no slots):** onboarding — "Save current as a slot to begin," then a prompt
  to `/logout` + `/login` as the second account and save that too.

## 9. Security model

- **DPAPI (CurrentUser scope)** for every slot blob and every backup, via `ctypes` →
  `Crypt32.dll` `CryptProtectData`/`CryptUnprotectData` (no third-party crypto dependency).
  Protects tokens at rest from other Windows users, malware, and disk/backup theft. It does
  **not** wall the two shared-login users from each other — acceptable and understood.
- **No self-implemented OAuth refresh.** A slot's `accessToken` may be expired, but its
  long-lived `refreshToken` lets Claude Code refresh on next launch. Safety rule:
  re-snapshot the outgoing account on switch-away (§6.2 step 1) so a token CC refreshed is
  never lost.
- Tokens are never logged. Network access limited to `api.anthropic.com`. Credential and
  network code confined to `api.py`.

## 10. Robustness & edge cases

| Situation | Behavior |
|---|---|
| `claude.exe` running during switch | Refuse; toast "Close Claude Code first". |
| Verify step fails after write | Auto-rollback from encrypted backup; toast error. |
| Missing/corrupt `.credentials.json` | Show "not logged in"; disable snapshot/switch-away. |
| Slot `refreshTokenExpiresAt` passed | Flag slot "needs re-login"; block switching to it. |
| `.claude.json` missing `oauthAccount` | Handle gracefully; treat as not-logged-in. |
| Second tray instance launched | `single_instance` lock prevents it. |
| Only one slot saved | Menu shows just "Save current as new slot". |
| Usage endpoint 401 | Mark auth expired; prompt re-login; keep last cached value. |

## 11. Testing (TDD)

- **`crypto.py`** — DPAPI encrypt→decrypt round-trip; tampered blob fails cleanly.
- **`accounts.py`** — snapshot then switch against a temp `CLAUDE_CONFIG_DIR`; assert
  target `accountUuid` becomes active **and** every non-identity `.claude.json` key is
  byte-for-byte unchanged.
- **`guard.py`** — mocked process scan correctly detects and ignores `claude.exe`.
- **`api.py`** — mocked `requests`; parse `utilization`/`resets_at`/per-model fields; 401
  handling.
- **Integration** — full switch in a temp home; induce a write failure and assert rollback
  restores the original state.

## 12. Packaging & distribution

- PyInstaller single portable `.exe` (mirror upstream `build.py` + `.spec`).
- Autostart via a `shell:startup` shortcut (reuse upstream `autostart.py`).
- `single_instance` ensures one tray app at a time.

## 13. Out of scope (YAGNI)

- More than the two accounts in daily use (design allows N slots, but no multi-account UX
  beyond a list).
- Driving the OAuth/browser login flow (setup uses normal Claude Code `/login` once).
- Cross-user isolation on the shared Windows login (not achievable and not wanted).
- macOS/Linux support (Windows-only; DPAPI and process guard are Windows-specific).
- Self-implemented token refresh.

## 14. Risks

- **Undocumented endpoints/fields.** `/api/oauth/usage` and the credential file shape are
  not officially contracted and could change; isolate all such coupling in `api.py` and
  `accounts.py` so a break is localized.
- **`.claude.json` surgical edit.** Must preserve all non-identity keys; covered by the
  integration test. Mitigated further by encrypted backup + verify + rollback.
