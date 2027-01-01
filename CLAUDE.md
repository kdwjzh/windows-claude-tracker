# CLAUDE.md: Claude / Codex / Antigravity / Grok Build usage monitor (Python) — handover notes

> For Claude Code: read this whole file before starting any work. This file holds the specs, decisions and rules; algorithm details (tokens, decryption, API formats) are in `docs/algorithms.md`. If the two disagree, this file wins.
> Version: matches app v2.6.0 | Maintainer: kdwjzh | **Reply to the maintainer in Traditional Chinese**

---

## 1. Goal

A **floating always-on-top Windows widget plus a tray icon** that periodically shows:

- **Claude** (Pro/Max subscription): 5-hour and 7-day usage percentages and reset countdowns. Claude shows usage only for paid plans: a Free account can't be tracked, and the widget says so (§3.3)
- **Codex (ChatGPT account)**: 5-hour and long-window (weekly or monthly) usage percentages and reset countdowns
- **Antigravity** (added 2026-11-23, ADR 0009): 5-hour and weekly quota from its local language server, only while Antigravity is running (§3.10)
- **Grok Build** (formerly Cursor; added 2026-12-18, ADR 0012): the included usage of the billing cycle and its reset time, the same number as Grok Build's own "Plan & Usage" panel (§3.11)

### Background

The Microsoft Store version of Claude Desktop moved its data to `%LOCALAPPDATA%\Claude-Data\claude_<publisher>\`, so tools that only look at the old paths can't find the token. Hence this Python rewrite, with **Claude Desktop** as the main token source.

### Non-goals

- No taskbar embedding (the old stage 9 was dropped on 2026-10-31: the floating mode is enough, and embedding into the Windows 11 taskbar is unsupported and expensive to maintain). Build a **floating, draggable, hideable, always-on-top widget above the taskbar** (§3.7); see ADR 0005
- No macOS/Linux support (but the pure logic in `core/` and `providers/` must be testable on Linux)
- No theme engine (internationalization was added to scope on 2026-10-30, see §3.8)
- No automatic background download: the update check only **checks and reminds**; the new version is downloaded only when the user presses "Update now" in About (§3.9, ADR 0007, revised 2026-11-05). No installer: the app stays a single portable exe
- No other services such as Copilot or OpenCode, and no Grok usage outside Grok Build (Grok chat, the Grok CLI pool of the unified plans; ADR 0012) (but the architecture must allow adding one without changing existing code, see §4.3)
- No multiple accounts (one Claude account + one Codex account + one Antigravity account + one Grok Build account)
- No reading `~/.claude/.credentials.json` inside WSL; no extra usage (`spend`) (decided 2026-10-31); per-model weekly limits (`weekly_scoped`, for example Fable) are shown in the hover card and tray tooltip only, never as widget rows (revised 2026-11-13, ADR 0008)

---

## 2. Decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Language | Python 3.12 (minimum 3.11) | Fast to develop; `datetime.fromisoformat` accepts `Z` only from 3.11 |
| Project layout | `pyproject.toml` + `src/` layout, package `usage_monitor` | Tests can't accidentally import files from the working directory; tool config in one place |
| Architecture | Layers (core → providers/platform → services → ui) + a service plug-in interface; dependency direction enforced by import-linter | Changing one feature doesn't ripple into others, see §4 and §5 |
| HTTP | `requests` + `truststore.inject_into_ssl()`, behind a `Transport` interface | Uses the Windows certificate store; tests can swap in a fake Transport |
| Decryption | `ctypes` calling `crypt32.CryptUnprotectData` + `cryptography.AESGCM` | No pywin32 dependency |
| UI framework | **PySide6 (Qt 6)**: `QWidget` for the widget, `QSystemTrayIcon` for the tray | Native rounded translucent frameless windows, dragging and per-monitor DPI; the cost is an exe of about 57 MB (v2.6.0) |
| UI look | **Design v1** (`docs/design/v1-*.png`: 10-segment bars, green/yellow/red). The two other directions (double rings, big numbers) are **not used** as the design; a ring layout is an optional choice (ADR 0014) | Decided 2026-10-29, see ADR 0001 |
| Default poll interval | 5 minutes, minimum 1 minute | |
| Token source order | CLI `.credentials.json` (only if not expired) → desktop new path → desktop old path (regular install) → desktop old path (Store) | See §3.1 |
| Token expiry | Desktop: just re-read. CLI: optionally run `claude -p . --no-session-persistence`, **off by default** | A CLI refresh uses a little quota |
| Refresh token | **Never used by this app** | OAuth refresh tokens rotate; using one would sign the official app out |
| Main API | `GET /api/oauth/usage`; fall back to the Messages API headers only on an "unsupported" 4xx | The fallback costs 1 token of quota |
| Start with Windows | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` | No admin rights needed |
| Single instance | Named mutex `Local\MyUsageMonitor_SingleInstance` | |
| Show/hide shortcut | `Ctrl+Alt+U` by default, changeable in Settings; a failed registration is reported | Still usable if it clashes with other software |
| Settings / log location | `%APPDATA%\MyUsageMonitor\settings.json`, `monitor.log` (RotatingFileHandler 1 MB × 2) | |
| Usage history | `%APPDATA%\MyUsageMonitor\history.db` (stdlib `sqlite3`): one row per reported window per successful poll (service, `session`/`long`/`scoped`, label, `fetched_at`, percent, `resets_at`), kept 90 days; errors and stale states are not recorded; any database error is only logged; "Clear usage history" deletes the file (added 2026-11-04). `scoped` rows hold each reported `Usage.scoped` window (Antigravity groups, per-model limits) with its label, so the Usage page can follow each group's own reset time (added 2026-12-04, ADR 0010) | Feeds the dashboard's Usage page; only numbers and times, nothing that identifies the account |
| Settings format | JSON with `schema_version`; newer versions migrate old settings automatically | New fields don't break old settings files |
| Quality tools | `ruff` (lint + format), `pyright`, `import-linter`, `pytest` (with `pytest-qt`, `pytest-cov`), `pre-commit` + `gitleaks` | See §5.4 |
| Version control | **Public** GitHub repo `https://github.com/kdwjzh/windows-claude-tracker`, default branch `main`. Never commit tokens, personal paths, account details or screenshots; `.gitignore` excludes `settings.json`, `*.log`, `dist/`, `build/`; `gitleaks` in `pre-commit` scans for secrets before each commit | Anyone can see the full history |
| Packaging | PyInstaller `--noconsole --onefile`, excluding unneeded Qt modules; **one exe only**: diagnostics run inside the app (a diagnostics window), no separate `diagnose.exe` (decided 2026-11-04, ADR 0006) | Users often didn't download the second exe, and "Run diagnostics" then showed an unreadable console error |
| App icon | `assets/app.ico` (a design file from the maintainer, 9 sizes from 16 to 256 px, **never generated or overwritten by code**): the exe icon (`--icon`) and the icon of every window and taskbar button (`QApplication.setWindowIcon()`); `__main__.py` sets the AppUserModelID `kdwjzh.WindowsClaudeTracker` first thing. The tray icon is still drawn dynamically from usage | When run with pythonw, the taskbar then doesn't show the Python icon or group it with other Python programs; the tray must reflect usage live |
| License | This project: MIT (`LICENSE`); Releases include `THIRD_PARTY_LICENSES.txt` (the PySide6/Qt LGPL-3.0 notice and the licenses of other dependencies); the README and the About page carry an unofficial-tool disclaimer | The exe bundles Qt, and the LGPL requires shipping the license and how to get the source |
| Releases | Push a `vX.Y.Z` tag → GitHub Actions (`windows-latest`) builds, tests and uploads the `.exe` files + SHA-256 to a GitHub Release | Every version is built in a clean environment; see §3.9 |
| Update check | **On by default**: checks the latest GitHub Release at start and every 24 hours and reminds the user about new versions; can be turned off in Settings. "Update now" in About downloads, verifies and switches to the new exe in place (ADR 0007) | See §3.9 |
| Internationalization | Traditional Chinese + English; follows the Windows display language by default and can be switched in Settings; the whole UI switches together; translation tables are plain Python dicts (`core/i18n.py`) | See §3.8, ADR 0004 |
| Documentation language | Project documents (README.md, CHANGELOG.md, CLAUDE.md, docs/) are in English, with README.zh-TW.md kept in sync with README.md; code comments and logs stay in Traditional Chinese; `diagnose` output follows the app language (§3.8) | Readable by international users and contributors; the app UI is already bilingual |

---

## 3. Technical specs

Full algorithm steps (decryption, scope parsing, API fields, the error classification table) are in `docs/algorithms.md`; this section lists specs and decisions only.

### 3.1 Where the Claude tokens are

| Source | Path | Format |
| --- | --- | --- |
| CLI | `%CLAUDE_CONFIG_DIR%\.credentials.json`, otherwise `%USERPROFILE%\.claude\.credentials.json` | Plain text: `claudeAiOauth.accessToken`, `claudeAiOauth.expiresAt` (ms) |
| Desktop (new) | Folders under `%LOCALAPPDATA%\Claude-Data\` matching `^claude_[a-z0-9]{13}$` (`claude_pzs8sxrjxfjjc` first) | OSCrypt v10 |
| Desktop (old, regular install) | `%APPDATA%\Claude\` | OSCrypt v10 |
| Desktop (old, Store) | Folders under `%LOCALAPPDATA%\Packages\` matching `^Claude_[a-z0-9]{13}$` + `\LocalCache\Roaming\Claude\` | OSCrypt v10 |

The new folder is **lowercase** `claude_`; the package folder is **uppercase** `Claude_`. An old folder that only holds a `.user-data-left.claude_<publisher>` marker file has been migrated.

The new path and both old paths are **all kept and searched in order** (decided 2026-10-31): the token is found for both the regular and the Store install, migrated or not.

### 3.2 Desktop decryption (Chromium OSCrypt v10)

Each desktop folder needs two files: `config.json` and `Local State`.

1. `Local State` → `os_crypt.encrypted_key` → base64-decode → must start with `b"DPAPI"` → strip those 5 bytes → `CryptUnprotectData` → 32-byte AES key
2. `config.json` → try `oauth:tokenCacheV2`, then `oauth:tokenCache` (**skip empty strings**) → base64-decode → must start with `b"v10"` → then a 12-byte nonce → the rest is "ciphertext + 16-byte tag" → `AESGCM(key).decrypt(nonce, rest, None)`
3. The plaintext is a JSON object whose keys look like `<install>:<user>:<base url>:<scope1> <scope2> …` and whose values are `{"token": "...", "expiresAt": <ms>}`

**Scope parsing**: split the key on spaces; in the first word, everything after the second-to-last colon is the first scope, and each remaining word is another scope.

**Token selection** (largest wins): `(has both user:inference and user:profile, has user:inference, expiresAt)`.

DPAPI is bound to the signed-in Windows user, so the app must run as a normal user.

### 3.3 Claude usage API

```http
GET https://api.anthropic.com/api/oauth/usage
Authorization: Bearer <token>
anthropic-beta: oauth-2025-04-20
```

- `five_hour.utilization`, `seven_day.utilization`: **0–100**; `resets_at`: ISO 8601 (UTC)
- If `five_hour` / `seven_day` is null, use the `limits[]` item whose `scope` is null and whose `kind` is `session` / `weekly_all` (field `percent`, or its alias `utilization`)
- Neither window present → treated as a format error
- Every `limits[]` item whose `kind` is `weekly_scoped` (per-model weekly limit, for example Fable) becomes a `Usage.scoped` window, labeled with `scope.model.display_name` (items without a name or percentage are skipped), in API order, so a new model shows up without code changes. `weekly_scoped_shares[]` (`limit_index` → position in `limits[]`, `allowance_percent_of_weekly`) fills `Window.share`. `spend` (extra usage) is not shown (§1)
- `seven_day_breakdown.rows[]` (added 2027-01-01) becomes `Usage.weekly_parts`: what the weekly limit was used for (Claude Code, chats, Cowork, Claude Duet, other) as `percent_of_limit`, never `percent` (the share of what was used). Claude Duet is not a service of its own: it uses Claude's limits. Its promotional dollar credit (until 2027-01-08) isn't in this API, and reading it from `claude.ai` with cookies was turned down by the maintainer (2027-01-01)

**Plan** (added 2026-11-13): `GET https://api.anthropic.com/api/oauth/profile` with the same headers. Only `organization.organization_type` (`claude_pro` → Pro, `claude_max` → Max, `claude_team` → Team, `claude_enterprise` → Enterprise; other `claude_xxx` → "Xxx") and, for Max, `organization.rate_limit_tier` (ending in `max_5x` / `max_20x` → "Max 5x" / "Max 20x") are read; the response also holds the email and name, which are never read, logged or stored. Called at start, when the token changes (compared by its SHA-256, in memory only) and every 24 hours; a failure only leaves `Usage.plan` empty (retried after 1 hour) and never fails the poll

**Free plan** (added 2026-11-14): the usage API answers HTTP 403 for a Free account. On a 403 the provider looks up the plan; when the profile API answers and the plan isn't Pro / Max / Team / Enterprise, it raises `AUTH` with reason `FREE_PLAN` and `retry_after` 24 hours instead of "sign-in rejected". When the plan can't be read, the 403 stays `REJECTED`

**Fallback** (only when the usage API returns a 4xx other than 401/403/429; 5xx never falls back):

```http
POST https://api.anthropic.com/v1/messages
Authorization: Bearer <token>
anthropic-version: 2023-06-01
anthropic-beta: oauth-2025-04-20
{"model":"claude-haiku-4-5","max_tokens":1,"messages":[{"role":"user","content":"."}]}
```

Read the response headers `anthropic-ratelimit-unified-{5h,7d}-utilization` (**0–1, multiply by 100**), `-{5h,7d}-reset` (Unix seconds), `-status` and `-representative-claim`. When `status == rejected` and both utilizations are 0, set the window named by the claim (`five_hour` / `seven_day`) to 100%.

### 3.4 Codex usage API

- Credentials: `%CODEX_HOME%\auth.json`, otherwise `%USERPROFILE%\.codex\auth.json`; read `tokens.access_token` and `tokens.account_id`
- `GET https://chatgpt.com/backend-api/wham/usage` with headers `Authorization: Bearer …`, `User-Agent: codex-cli` and `ChatGPT-Account-Id: <account_id>` (only when present)
- `rate_limit.primary_window` / `secondary_window`: `used_percent` (0–100), `reset_at` (Unix seconds), `limit_window_seconds`
- Use `limit_window_seconds >= 86400` to decide which window is the long one; never rely on primary/secondary order
- **The long window isn't always 7 days**: Codex's long window has been measured at 30 days (`limit_window_seconds = 2592000`). Row labels come from `limit_window_seconds` (18000 → `5h`, 604800 → `7d`, 2592000 → `30d`) and are stored in `Window.label`
- Some accounts have **only a 30-day window and no 5h window**: an unreported period is still drawn as an empty bar showing 0%
- Plan (added 2026-11-13): `plan_type` from the same response, first letter capitalized (`free` → Free, `plus` → Plus), into `Usage.plan`

### 3.5 Error classification and scheduling

| Situation | Class | Scheduling |
| --- | --- | --- |
| No token found | Auth | Stop calling the API; compare the credential signature every 60 seconds and resume only when it changes |
| Token expired | Auth | Same as above |
| HTTP 401/403 | Auth | Same as above |
| HTTP 403 on a Claude Free account (`FREE_PLAN`) | Auth, not an error to fix | Paused like auth, but also retried after 24 hours (`retry_after`); no notification, no red |
| Antigravity not running (`NOT_RUNNING`, §3.10) | Auth, not an error to fix | Paused like auth until the hub files change; no notification, no red |
| HTTP 429, 5xx | Transient | Exponential backoff `30s × 2^(n-1)`, capped at the poll interval; with `Retry-After`, use the larger value |
| Connection failure, timeout | Transient | Same as above |
| Other 4xx | Unsupported (Antigravity, Grok Build: transient, format error) | Claude falls back to the Messages API; the others back off |
| Bad JSON or no windows at all | Transient | Same as transient, and log it |

Other rules:

- **Each service polls, records errors and backs off independently**: a Claude error never affects Codex's display or schedule
- Auth errors raise a system notification **once**; the flag resets when the error clears
- On failure, keep the last data and mark it `stale`
- The next poll is counted from the start of the round, not from when each service answered: otherwise the services drift apart, and the rings turn once for each of them instead of together (added 2026-12-25)
- A changed interval also moves the poll that is already scheduled, counted from the start of the last successful round (retries after an error and auth pauses keep their own times); waiting for the old one first looked as if automatic updates didn't work (found in real testing, 2026-12-25)
- When the short or long window's `resets_at` is near (`Usage.scoped` windows don't count), schedule another poll at `resets_at + 10 seconds`
- Countdown text is redrawn every 60 seconds without calling the API
- **Sleep and resume** (added 2026-11-04): on `WM_POWERBROADCAST` / `PBT_APMRESUMEAUTOMATIC` (`platform/power.py`) the UI redraws and polls immediately; as a fallback that doesn't depend on Windows messages (Modern Standby may not send one), the polling thread never waits longer than 60 seconds before comparing wall-clock time with each service's next due time
- Only one poll runs at a time; manual refresh wakes the loop with a `threading.Event`

**Credential signatures**: the CLI file uses "path + size + mtime"; the desktop app uses the SHA-256 of the `oauth:tokenCache*` ciphertext; Antigravity uses name + size + mtime of every `hub_*.json`; Grok Build uses the SHA-256 of the stored `cursorAuth/accessToken` value. **Don't use the mtime of the desktop `config.json`**: the desktop app rewrites it often, for example to save the window position.

### 3.6 Data model (`core/models.py`)

```python
@dataclass(frozen=True)
class Window:
    available: bool = False  # the service reported this window (0% counts), as opposed to "no data"
    percent: float = 0.0  # 0–100
    resets_at: datetime | None = None  # UTC aware
    label: str | None = None  # "5h", "7d", "30d" or a model name; UI default when None
    share: float | None = None  # scoped limits: max share of the weekly limit (0–100)


@dataclass(frozen=True)
class Usage:
    session: Window  # short window (5h)
    long: Window  # long window (7d / 30d)
    fetched_at: datetime
    scoped: tuple[Window, ...] = ()  # per-model weekly limits (weekly_scoped), API order
    plan: str | None = None  # plan name: "Pro", "Max 5x", "Free", "Plus"; None when unknown
    weekly_parts: tuple[
        WeeklyPart, ...
    ] = ()  # what the long window was used for: key, name, percent


@dataclass(frozen=True)
class ProviderState:  # maintained by the services layer; the UI only reads this
    provider_id: str
    usage: Usage | None  # last successful data
    error: PollError | None  # last error; None on success
    stale: bool  # usage is old (the last poll failed)
    source_label: (
        str | None
    )  # "desktop" / "cli" / "codex_cli" / "antigravity" / "grok_build"; translated by the UI, never a token
```

Every dataclass is `frozen=True`: once created, data can't be quietly changed by another module.

### 3.7 UI: design v1

Designs: the 5 images `docs/design/v1-*.png` (2× resolution). **The implementation must match these images**; the text below gives exact values, and where image and text differ, the text's values win.

| Artboard | File | Content |
| --- | --- | --- |
| 1 | `docs/design/v1-1-placement.png` | The widget on the desktop and where the tray icon is (the image shows the widget dragged higher; the **default position** is still as described below: bottom right of the work area, 8 px from the edges) |
| 2 | `docs/design/v1-2-states.png` | The widget's 8 states (the basis of the `viewmodel` golden tests) |
| 3 | `docs/design/v1-3-interactions.png` | Hover card, context menu, drag snapping, show/hide |
| 4 | `docs/design/v1-4-tray.png` | The tray icon's 4 states, tooltip, tray menu, Windows notification |
| 5 | `docs/design/v1-5-settings.png` | Settings window |

The images use Noto Sans CJK (Segoe UI wasn't available where they were exported); the app uses `Segoe UI Variable` / `Microsoft JhengHei UI`.

The UI text examples below are in Traditional Chinese because the designs are; every string also has an English version in `core/i18n.py` (§3.8).

**Floating widget (artboards 1 and 2)**

```
┌───────────────────────────────────────────────────────────────────┐
│ ┃  Claude                              │  Codex                   │
│ ┃  5h  ■■■■□□□□□□  42% · 2時13分      │  5h  ■□□□□□□□□□  12% · 3時40分 │
│ ┃  7d  ■■□□□□□□□□  18% · 4天3時       │  30d ■□□□□□□□□□  6% · 29天     │
└───────────────────────────────────────────────────────────────────┘
```

- Dark panel `#232428`, 1 px border `#3a3c42`, 8 px corner radius; a 3 px drag handle `#5b5f67` on the left; a 1 px divider between the two columns
- **Each column shows the service name on top** (10 px) in the service's own color: Claude orange `#e08a5f`, Codex white `#ffffff`, Antigravity blue `#5b9cff`, Grok Build purple `#b48cff` (light theme: `#c25a2c` / `#1f1f1f` / `#1a5fd0` / `#7a4fd6`; Grok Build's colors chosen 2026-12-18: Grok's brand is black and white like OpenAI's, white is Codex's, and Grok's orange `#FF6308` is too close to Claude's); any other service uses `#a0a4ab`. **When adding a new service, ask the maintainer which color it should use**; without an answer, keep the default (colors live in `Palette.provider_titles`, decided 2026-11-02); **each column shows its own period labels** (Codex may show `30d`)
- **Plan badge** (added 2026-11-13): right after the service name, a small badge with the plan (`Usage.plan`, letters uppercased: 「PRO」「MAX 5x」「FREE」): 8 px bold text with a 1 px rounded outline, both in the service's title color, 11 px tall, 3 px padding, 4 px after the name; the status text (「未登入」, 「12 分鐘前」) follows the badge. **The badge never widens the widget**: column widths ignore it, and when it doesn't fit it isn't drawn (maintainer's choice). The hover card title becomes 「Claude · Pro」; the tray tooltip has no plan
- Each row (16 px tall, 11 px text): label (at least 21 px wide) + 10-segment bar (each segment 6×11 px, 2 px gap, 2 px radius; sizes reduced on 2026-11-02 to make the widget smaller) + (a red `!` only on error) + text (about 92–112 px wide, enough for at least 「滿 · 20:15 重置」/ "Full · resets 20:15")
- Bar fill: **each 1% fills a tenth of a segment**, left to right (42% → 4 full segments + 2/10 of the fifth; 0% → empty); the percentage is rounded to a whole number first so the bar matches the text (decided 2026-11-02)
- Bar colors: < 70% `#35c27a`, 70–89% `#f0b232`, ≥ 90% `#f05a46` (every lit part of the bar uses the same color); empty segments `#3b3e45`
- Text color `#e6e6e6`; secondary text `#a0a4ab`
- States (artboard 2):
  - **Reset time passed** (no new data yet, for example right after waking from sleep): the bar empties and the text becomes 「已重置 · 更新中」/ "Reset · updating"; the tray bar and hover card show 0% too (added 2026-11-04)
  - **Limit reached**: the text becomes 「滿 · 20:15 重置」/ "Full · resets 20:15" (the local reset time); when the reset is 24 hours or more away it becomes 「滿 · 17天」/ "Full · 17d" instead, the same countdown as other rows, since a bare time reads as today (monthly windows such as Grok Build's Auto; maintainer's choice, 2026-12-18)
  - **Can't find a sign-in**: the bar turns all gray `#4a4d55`, a red `!` follows, the text is `—`, and a red reason appears next to the column name (for example 「未登入」/ "Not signed in", `#f08b7d`); the other column is unaffected
  - **Claude Free plan** (added 2026-11-14): badge 「FREE」, muted 「不支援」/ "Unsupported" next to the name, empty bars with `—`; hover card, dashboard status and diagnostics say Claude shows usage only for paid plans; no notification, no tray dot
  - **Antigravity not running** (added 2026-11-23): muted 「未開啟」/ "Not running" next to the name, empty bars with `—`; no notification, no tray dot
  - **Grouped rows** (added 2026-11-23): when a service reports no short window and exactly two `Usage.scoped` windows (Antigravity's free / Google AI Plus quota until 2026-11-30: weekly per model group), the two rows show those windows with their labels (「Gem」, 「C/G」) instead of 5h / 7d (only for Antigravity, `viewmodel.GROUPED_ROWS`: Grok Build's 「Auto」 / 「API」 are also two `scoped` windows without a short window, but its rows stay 5h / 30d); the hover card then lists only those, and the tray tooltip doesn't repeat them. With no short window and a single `scoped` window equal to the long one (Google AI Plus after 2026-11-30: only Gemini), the rows stay 5h / 7d and that window isn't listed again in the hover card or tooltip (added 2026-12-15). The tray icon, Usage page and history still use the short / long windows
  - **Stale data**: the bar turns dark green `#5f7d6c`, the text dims to `#7c8088`, and 「12 分鐘前」/ "12 min ago" appears next to the column name
  - **Only one service enabled**: the other column disappears and the widget narrows automatically
  - **Locked**: the drag handle becomes a lock icon
  - **Light theme**: follows Windows; background `#f3f3f3`, border `#d4d6db`, text `#1f1f1f`, secondary `#5f6368`, empty segments `#d9dbe0`

**Interactions (artboard 3)**

- After hovering 0.5 seconds, a detail card appears above the widget, with the same width for every service (pushed inward at a screen edge; the widest card decides the width and the tallest decides above or below). With bars it is centered above the hovered service, with rings it stays centered on the widget, because the rings are close together (maintainer's choices, 2026-12-25): service name, data source, each period's percentage and 「今天 20:20 重置（2時13分後）」/ "Resets today 20:20 (in 2h 13m)", last update time, and at the bottom right a framed 「雙擊」 followed by 「刷新用量」/ "Double-click" "Refresh usage", the same words and frame as the context menu (`painter.paint_key_hint`), in the main text color and a little larger than the update time, because the small gray 「雙擊立即更新」 was easy to miss (maintainer's choice, 2027-01-01). Per-model weekly limits (`Usage.scoped`, for example Fable) get one extra line each below the periods, labeled with the model name, with 「 · 最多用每週上限的 50%」/ " · up to 50% of the weekly limit" when the API reports a share (added 2026-11-13). Below those, Claude's card lists what the weekly limit was used for (`HoverVM.parts`, added 2027-01-01, maintainer's choice): 「Code 42% 占每週上限」, 「聊天 6%」, 「Duet 1%」, all in secondary gray because they aren't limits of their own; 0% is left out, and all of them are once the weekly reset time has passed. Only the hover card has them: the Usage page shares `HoverVM.lines`, so they are kept apart
- Context menu: **Open dashboard** (opens the Settings window) / — / Refresh usage (framed hint: Double-click) / — / Lock position / Widget layout › (Bars, Rings; added 2026-12-25) / Ring direction › (Horizontal, Vertical; only with rings; added 2026-12-25) / Opacity › (100%, 90%, 75%, 60%) / — / Hide widget (Ctrl+Alt+U) / AI services to monitor › (Claude ✓, Codex ✓, Antigravity, Grok Build) / Check for updates (opens Settings → About and checks at once; added 2026-12-17) / Open log / — / Quit
  - "Open dashboard" is first and bold (`QMenu.setDefaultAction`) in both menus: in the middle of the list it was easy to miss. The refresh item says what it refreshes (「刷新用量」): 「立即更新」 alone is also the button that updates the app. The widget menu's 「雙擊」 next to it has a frame (`menu.HintMenu` paints it, because the menu style can't) and lines up with the shortcut text; 「雙擊小工具」 was turned down as too long (maintainer's choices, 2027-01-01)
  - "Reset position" was removed from this menu on 2026-12-25 (the maintainer hardly used it); it stays in the tray menu, which works even when the widget is off screen
- While dragging, show a blue outline `#7fb3ff`; on release within 12 px of a work-area edge, snap to it (8 px from the edge after snapping)
- Show/hide: tray left-click, the shortcut (`Ctrl+Alt+U` by default, changeable in Settings), or the context menu. Auto-hide in full screen: a maximized window **with a title bar** isn't full screen (even when its rectangle covers the screen, for example with an auto-hiding taskbar), while a window **without a title bar** that covers the whole screen is, maximized or not — such as a video in full screen in a maximized browser (`platform/fullscreen.is_fullscreen_window`, revised 2026-11-04); a manual hide is never undone by leaving full screen

**Tray and notifications (artboard 4)**

- **A single tray icon** (decided 2026-10-31): it draws both periods of one service, chosen in Settings with `tray_icon` (revised 2026-11-04): `"auto"` (default, revised again 2026-11-04 to replace `"highest"`) or a service id. Auto draws the service whose usage went up most recently: on each successful, non-stale poll, a service counts as "in use" when either period's percentage is higher than at its previous poll (drops from a reset don't count; `ui/viewmodel.RecentUse`, kept in memory only); services in error are skipped. Until any increase is seen (right after start), it draws the highest usage (largest period percentage, periods whose reset time has passed count as 0, ties go to the earlier service) among services reporting both a short and a long window (5h + 7d: a paid plan), or among all services when none does. If the chosen service isn't enabled, it draws the first enabled one. The red and gray dots still cover every enabled service; the tooltip has one line per service
- Icon: 64×64 dark rounded square, top bar 5h, bottom bar 7d, same color rules as above
  - **Red dot** = needs action (not signed in, expired, rejected)
  - **Gray dot** = stale data (temporarily unreachable)
- Tooltip: one line per service, for example `Claude 5h 42% · 2時13分 | 7d 18% · 4天3時 | Fable 94% · 1時00分`, **at most 127 characters** in total; per-model limits are appended only when the whole tooltip still fits, otherwise all of them are left out (the hover card always has them). The tray icon still draws only the short and long periods
- Tray context menu: **Open dashboard** (opens the Settings window) / — / Show widget ✓ / Refresh usage / — / Lock position / Reset position / — / Start with Windows ✓ / AI services to monitor › (Claude ✓, Codex ✓, Antigravity, Grok Build) / Check for updates (opens Settings → About and checks at once; added 2026-12-17) / Open log / — / Quit
  - When a new version exists, the **top** of the menu gets an extra 「有新版本 v1.2.0 →」/ "New version v1.2.0 →" item + separator, which opens Settings → About (revised 2026-11-05, ADR 0007); the tray icon gets a blue dot `#7fb3ff` at the bottom right (a different spot from the red and gray dots, so they can appear together)
- Windows notifications appear only when action is needed, once per error type; clicking one runs diagnostics (Qt tray notifications don't support the buttons shown in the design). A temporary network outage never notifies
- **Diagnostics window** (added 2026-11-04, not in the designs; `ui/diagnose_window.py`): opened by Settings → Advanced → "Run diagnostics" and by clicking a sign-in error notification. Shows the full `diagnose` report (monospace, scrollable, selectable, read only) with "Copy" and "Run again" buttons; the report runs on a background thread and comes back through a Qt signal, showing 「診斷中…」/ "Running diagnostics…" with the buttons disabled meanwhile; an exception shows a one-line error (details in the log) and never crashes the app; closing only hides it. `ui` can't import `diagnose` (same layer), so `bootstrap.py` injects `diagnose.report_text` into the `Controller`

**Settings window (artboard 5)**

- Windows 11 style, navigation on the left: Usage / General / Appearance / Advanced / About (opens on Usage; `controller.ABOUT_PAGE` is About's position, so change it when adding a page before it)
- Usage (added 2026-11-04, redesigned 2026-12-04 in ADR 0010, not in the designs): one card per enabled service, laid out in 1–3 columns by width (`column_count`: at least 360 px per column, never more columns than cards; the window opens at 1100×600, so two columns (height lowered from 760 by the maintainer, 2026-12-04)). Each card, top to bottom: the service name in its title color + plan badge (`USAGE_BADGE_HEIGHT` tall, centered in the title row; Antigravity with two or more groups also gets 「Gem｜C/G」 buttons; the choice lives in memory only, default is the group with the highest weekly use; only groups recorded within one period (the group's longest) of the newest record count, so a group a plan change removed (Antigravity Plus lost 「C/G」 on 2026-11-30) neither shows nor gets picked, added 2026-12-15); the current numbers and reset times (same text as the hover card; cards in one grid row are padded to the tallest, measured with `heightForWidth` at the card's real width after layout and again on resize — a wrapped label's `sizeHint` assumes a narrower width on Windows and counted extra lines, leaving a large gap; found in real testing, 2026-12-04); three summary cards (with a 5-hour window: times blocked this period, actual usage at the same point of the previous period — 「上週同期」 for 7-day periods —, and the average long-limit share of one full 5-hour window over the last 14 days, needing two; long-only: used this period, same point last period, last 8 days; summary card text wraps and shows in full: the row is at least `KPI_HEIGHT` and grows to the tallest card in the same grid row, measured like the status block below — a fixed height clipped the wrapped second line, found in real testing, 2026-12-04, and the maintainer chose wrapping over 「…」); this period's pace (API percentage against an even-pace dashed line, early resets marked, run-out estimate from the last 24 hours); 「熱力圖｜5h 視窗」 (8 days × 24 local hours of long-limit increases with time at the 5-hour limit, or a calendar of 5-hour windows; services without a 5-hour window get only the heat map); and earlier periods overlaid by actual usage (up to 4 periods, 3 for 30-day ones). All cards in one grid row get the same fixed height, that of the tallest (`_align_status`; left to the layout, the new height sometimes came too late and the shorter card's last chart was cut off, found in real testing, 2026-12-26). Rows have fixed heights (`theme.py`; the status block and summary cards are aligned per grid row instead) and empty rows say so at the same height, so cards in one row line up. A service with no window and no history (Claude Free, Antigravity never opened) shows only its status. Antigravity's rows come from its per-group `scoped` history, never its `session` / `long` rows. Data rules (increases, early resets, 5-hour windows, a 0% sample never starts a period) are in ADR 0010 and `ui/usage_vm.py`; history is read for max(8 days, 4 periods), at most 90 days; drawn with `QPainter`, never `QtCharts`. Today's date (the last row of the heat map and the 5-hour window calendar, and today's tick under the pace chart) is drawn in bold accent blue `#7fb3ff` so today stands out (added 2026-12-17, maintainer's choice). **Hovering the line charts** (added 2026-12-17): on the pace chart and the period overlay a dashed vertical line follows the mouse with a dot on each line, and a `QToolTip` shows the values at that moment (the last sample at or before it, like the drawn steps; `—` without data): pace — time, usage, even pace and the latest early reset (only even pace right of "now"), the blue line thickens when the mouse is on it; overlay — 「第 4 天 6 時」 / "Day 4, 6h", this period first then newest to oldest, then even pace. On the overlay the line nearest the mouse vertically (≤ `HOVER_TOLERANCE` 8 px; ties go to this period, then the newer period) lights up — past periods bright orange `#ff9f43` (`HOVER_HIGHLIGHT`, maintainer's choice) and thicker, this period thicker blue — drawn on top, the others dim; its tooltip row gets 「▶」 in the same color. Values come from `usage_vm.pace_at` / `overlay_at` / `nearest_line`. **Card order** (added 2026-12-04): drag the handle 「⠿」 left of the service name, or use the 「⋯」 menu (move to first / earlier / later / last, restore default order; items at an end are disabled), saved at once as the order of `providers` (settings v4, ADR 0011; `usage_order` from v3 was merged into it by the migration). "Restore default order" sorts the enabled services as Claude / Codex / Antigravity / Grok Build; ids the app doesn't know keep their place. While dragging, a 3 px `#7fb3ff` line shows where the card lands (above/below in one column, left/right with more) and the page scrolls within 40 px of its top or bottom, also while the mouse rests there; releasing outside the page cancels. **The drag never uses `QDrag`**: on Windows the system drag loop blocks Qt's event loop, so timers don't run, a resting mouse sends no events and the wheel does nothing (found in real testing, 2026-12-04); the grip reports mouse positions itself (`usage_page.DragGrip` → `UsageGrid.drag_move` / `drop`). **The widget columns, the tray tooltip lines and the Usage page cards share this one order** (revised 2026-12-17, ADR 0011; until then only the Usage page followed it): turning a service on appends it at the end (turning it off and on again doesn't remember its old place), turning one off removes it and keeps the rest. The on/off lists (context menus, Settings → AI services to monitor) always stay Claude / Codex / Antigravity / Grok Build (maintainer's choices)
- Font: **bold** everywhere; Traditional Chinese uses Microsoft JhengHei (微軟正黑體), English keeps the widget's font list (`theme.FONT_FAMILIES`) (decided 2026-11-02)
- Menus inside the dashboard (the Usage page's 「⋯」) are styled fully by the stylesheet, including `QMenu::item:disabled` (`DialogPalette.disabled_text`): the stylesheet's `QWidget { color }` rule otherwise paints disabled items in the normal text color, so they look clickable (found in real testing, 2026-12-04)
- General: Updates (refresh interval, start with Windows), Widget (show, lock position, hide in full screen, show/hide shortcut, language), AI services to monitor (「AI 監控對象」; Claude, Codex, Antigravity and Grok Build switches + connection status and source — the same on/off as the context-menu submenu — and 「系統匣圖示顯示」/ "Tray icon shows": 「自動（最近使用的）」/ "Auto (most recently used)" / Claude / Codex / Antigravity / Grok Build)
- Appearance (added 2026-12-25, maintainer's choice; until then both were under General): widget layout (「小工具版面」: 「長條」 / Bars, 「圓環」 / Rings; picked by clicking a sample, not from a drop-down: `layout_sample.py` draws the real widget with fixed example numbers, so a new layout gets its sample from `LAYOUT_CHOICES` and its own `layout` / `paint`), interface style, theme and opacity slider (smaller, indented cards under the style, hidden with Glass, which has its own colors; the theme was under General until later on 2026-12-25; the diagnostics window still follows the theme)
- Advanced: allow CLI token refresh (off by default), open log folder, run diagnostics, clear usage history (asks for confirmation first)
- About (not in the designs; follow this description): GitHub icon + current version `v1.2.0` + "Check for updates" button (refresh icon); below it a status line: "You're up to date" / "Version v1.3.0 is available" (with "Update now" — packaged exe only, when the release has the exe and `SHA256SUMS.txt` — and "Download", which opens the Release page) / "Downloading v1.3.0… 45%" (percent shown when the server reports the size) / "Starting v1.3.0…" / "Update failed. Use Download to update by hand" / "Can't check right now"; a "Check for updates automatically" switch (on by default); "Skip this version"; project page, license (MIT); and a disclaimer line at the bottom ("Unofficial tool, not affiliated with Anthropic, OpenAI, Google or xAI. Claude, ChatGPT, Codex, Antigravity, Grok Build and Cursor are trademarks of their respective owners." and the Chinese equivalent)
- Changes apply immediately; there is no "Save" button
- **Recalculating the Usage page is slow** (30–60 ms per service) and blocks every animation, so it runs only when the services or their data change, and while another page is open it waits until nothing has changed for `USAGE_IDLE_MS`, then does one service at a time (opening the page finishes the rest at once). Before, every setting change froze switches and lists for 0.2–0.3 seconds (found in real testing, 2026-12-26)

**Ring layout** (added 2026-12-25, ADR 0014): `widget.layout` in `settings.json`, `"bars"` (default, everything above) or `"rings"`; independent of the interface style and the theme. A pill-shaped panel (corner radius = half the height) with four grip dots (the lock icon when locked) and one ring per service (`theme.RING_METRICS`, `ui/widget/rings.py`, `viewmodel.RingVM`):
- Outer ring + percentage below = the short window, thin inner arc = the long window; without a short window the outer ring is the long window and there is no inner arc (Antigravity's groups: the highest one)
- Outer ring color: the service's title color, yellow from 70%, red from 90%; inner arc: text color, with the same yellow and red. With glass both arcs glow (`rings._light_arc`, `theme.RING_LIGHT`, `RING_HALO`; more vivid than the title colors, which are pale for text contrast; stale and failed rings don't glow; maintainer's choice, 2026-12-26)
- Logo in the middle (`theme.RING_METRICS.logo_px`, 9 px; maintainer's choice, 2026-12-25): the unmodified files in `assets/logos/` from Lobe Icons, `<service id>.png`, or `<service id>-white.png` / `-black.png` (dark / light panel) for single-color logos. Codex uses the OpenAI logo, Grok Build the Grok logo. **Never recolor, dim, turn or redraw a logo**, and use logos only to show which service a ring belongs to, never in the app icon or the README's title: the companies' brand rules forbid changes, and Anthropic's and OpenAI's also ask for permission, which this project doesn't have; the maintainer accepted that a logo may have to be removed on request (ADR 0014). Without a readable file the ring shows a letter instead: the first letter of the name, X for Codex (`viewmodel.RING_LETTERS`; a new service must not repeat a letter), so deleting a file is enough to remove a logo
- Error: gray ring and a red `!` instead of the percentage; stale: the dark stale colors; loading, Claude Free, Antigravity not running: empty ring and `—`. Reasons, reset times and the plan are in the hover card only
- The outer ring and the inner arc turn twice together (`RING_TURNS`, `RING_SPIN_MS`; maintainer's choice; the outer ring since later on 2026-12-25) when new data arrives, after automatic updates as well as after a double-click. All rings start at the same moment, each one further right `RING_SPIN_STEP_MS` slower (maintainer's choice, 2026-12-25): the services' data arrive 0.3–1.4 seconds apart, so the first one starts every ring and later ones don't restart them; stale and failed rings don't turn. The inner arc takes `RING_INNER_SPIN` (0.8) of its ring's time, so it turns a little faster (maintainer's choice, 2026-12-25). They never turn continuously. The spin uses its own timer at the screen's refresh rate and `time.perf_counter()`: `QVariantAnimation` runs at about 60 frames a second and `time.monotonic()` only advances every 16 ms on Windows, and both looked jerky at 120 Hz (found in real testing, 2026-12-25). Nothing slow may run on the main thread while it turns: an open dashboard is updated only after the last arc stops (`UsageWidget.spin_finished`), because recalculating the Usage page for each service's new data froze the arc for over 0.12 seconds each time (found in real testing, 2026-12-25)
- 40 px tall, 121 px wide with two services (the maintainer dragged a preview to this size, 2026-12-25). The percentage is only 4 px from the edge, so on glass the bent edge is thinner on short windows (`GlassMetrics.bezel_part`) and the glow is `RING_METRICS.glow_size`; the contrast test covers the glow too
- Switching layouts goes through `UsageWidget.switching()`: the widget is invisible (window opacity 0) while its size and position change and until the glass image of the new size is ready (at most `SWITCH_WAIT_MS`), and this happens before anything slow such as refreshing the dashboard. Otherwise the shrunk window showed the old bars cut off for 0.25 seconds (found in real testing, 2026-12-25)
- **Direction** (added 2026-12-25, maintainer's choice): the rings lie in a row (default) or stand in a column (`rings.layout(upright=True)`, 40 px wide, 118 px tall with two services). Dragged past the left or right edge of the work area and held still for 1.2 seconds (`FLIP_HOLD_MS`; 2 seconds felt too long; the hand may shake by `FLIP_STILL_PX`) they become a column, past the top or bottom edge a row (`placement.is_upright`); near an edge, snapped to it, elsewhere on the screen or past two edges at a corner, nothing turns. They turn while the mouse button is still down, so the user sees it before letting go; released earlier, the widget only moves. Turning on release, and turning near the edge, were tried first: both also turned when the user only wanted to move the widget. After turning the widget sits at the edge, even when the mouse is then outside it, otherwise it would ask to turn back. The direction can also be picked by hand at any position: 「圓環方向」 / "Ring direction" in the widget's context menu and, as a smaller indented card, under the layout samples in Settings → Appearance (both only with rings). It is saved (`widget.upright`) and survives switching to bars and back; "Reset position" lays the rings down. Bars never stand up. The hover card appears beside the column, toward the middle of the screen
- When the size changes with the text, `placement.keep_anchor` keeps the edges nearest the screen's edge in place. Switching layouts instead starts from where the user last placed the widget (`Controller._home`, in memory only; `placement.relayout`): at a screen edge it stays at that edge, elsewhere the centers line up, pushed inward when it doesn't fit, so switching back always returns to the same place. Working from the current position each time let the widget wander to the left edge (found in real testing, 2026-12-25). A widget that was never moved goes to the default position
- With the blur fallback the panel keeps small corners, because Windows can't blur a pill shape

**Glass background** (added 2026-12-25, ADR 0013; labeled experimental until later that day): `widget.glass` in `settings.json`, off by default, chosen under Settings → Appearance → 「介面樣式」 / "Interface style" (named 「小工具樣式」 until it also covered the hover card and the dashboard; 「一般」 / Normal, 「玻璃」 / Glass; a drop-down separate from the theme, maintainer's choice); with Glass, the theme and opacity cards and the opacity context-menu item are hidden. The hover card uses the same glass (added 2026-12-25): it stays invisible (window opacity 0, set already when it hides) until its first glass image is ready (about 0.1 s): painting nothing isn't enough, because Windows first shows the window's old content again, which looked like two quick flashes (found in real testing, 2026-12-25); and a percentage of 90% or more is written in `error_text`, because the bar red as text has a contrast of only 3.2 on bright backgrounds. **The hover card grows out of the widget** (added 2026-12-25, maintainer's idea; glass only): a drop rises from the hovered service, pulls a thin neck, breaks off and spreads into the card with a small wobble (`theme.LIQUID_MS`, shapes in `ui/widget/liquid.py`, melted together in the shader; upright widgets grow it sideways); the text fades in near the end. The card's window is 6 px larger on every side than the card, so the neck can touch the widget (`HoverCard.card_rect` is the card itself); with the blur fallback there is no margin and no animation, because Windows blurs the whole window. During the 0.6 seconds the glass thread only draws and captures nothing, because each capture waits about 10 ms. **The dashboard** (added 2026-12-25) uses Windows' public acrylic instead of the refraction (`blur.enable_titled`): a normal window can be partly covered, and the capture would show the covering window in the glass. Its colors are `theme.DIALOG_GLASS` (`#AARRGGBB`, dark in both themes); Windows turns the acrylic solid gray while the window is inactive (its own behavior); when acrylic isn't possible (before Windows 11 22H2, transparency effects off) the dashboard keeps its normal look. `WA_TranslucentBackground` must be set before the window exists, so changing the style rebuilds the dashboard in place (same page, size and scroll position; the new window stays cloaked, `topmost.set_cloaked`, for `SWAP_DELAY_MS` while it paints and only then replaces the old one: showing it at once flashed a blank window for up to 0.3 seconds, and uncloaking without the wait still flashed, found in real testing, 2026-12-25), and a translucent window ignores the stylesheet's background, so `SettingsDialog.paintEvent` draws it. Everything in the dashboard is a piece of glass (`glass_panes.py`, `theme.PANE_*`, `theme.NAV_*`; the side bar first, the rest later on 2026-12-25, maintainer's choice): a bright edge fading to the right, faint on cards and summary boxes, brighter on buttons, combo boxes, switches and the selected page or layout sample, and lit all around on the layout sample in use (`PANE_IN_USE`, added 2026-12-26) and under the mouse (`paint_hover`, the same glow as the widget's edge: only brightening the fill, which the text contrast limits, was invisible on dark backgrounds, found in real testing, 2026-12-26). It is painted, not refracted, because the acrylic behind it has nothing left to bend; the stylesheet can't draw such edges, so an event filter paints the glass before the widget paints itself, and the stylesheet's own backgrounds are transparent. Drop-down lists and the Usage page's 「⋯」 menu are glass too; the item under the mouse gets a fainter pill than the chosen one, like the side bar, and the pill flows after the mouse. They grow out of their button exactly like the hover card (`PopupGlass`, one per dashboard; `POPUP_GROW_MS`, 6 px away from the button) and shrink back on closing (`GlassBackdrop.shrink`; 2026-12-26, maintainer's choice after an own drop shape looked wrong). The glass is a separate click-through window behind the list; the list itself holds only the text, is raised above the glass, and is left out of the capture (`BackdropCapture.skip`). It fills itself almost transparently, because clicks go through fully transparent pixels. Without the refraction the glass window is blurred or opaque. Qt's own scroll and fade effects are turned off just for these: they first showed an empty strip. The "Clear usage history" confirmation is acrylic like the dashboard (`glass_box`); tooltips stay opaque. The normal style must keep its Windows 11 look unchanged. **Everything that moves flows** (`flow.Flow`, `liquid.slide_at`; maintainer's choice, 2026-12-25): the side bar's pill, the selected segment button and layout sample, and a switch's knob, a see-through piece of glass taller than its track with blue light shining out of it while on (`theme.SWITCH_*`, after a picture the maintainer chose, 2026-12-26). Between layout samples and segment buttons (`Flow(pour=True)`, `liquid.pour_step`, `theme.POUR_*`; 2026-12-26) the glass pours like water: each edge follows its own spring, the front one stiff and the back one loose, with a thin neck in the gap between the two boxes, and it never leaves the row. The side bar's way (`slide_at`, at most `STRETCH` longer) looked like a stiff board on boxes this wide (found in real testing, 2026-12-26). The faint glass of a box fades out and in instead of vanishing. Each widget tells `Flow` on every paint what it wants to look like, so changes made elsewhere (menus, keyboard) flow too. A `Flow` or event filter must have one of our own widgets as its parent, never one Qt made (a combo box's popup or viewport): Python drops its wrapper and the child loses its attributes (found in tests, 2026-12-25). For the side bar: the front edge goes first (`NAV_SLIDE_MS`), the back edge follows, it stretches by at most `liquid.STRETCH` and settles; the page under the mouse gets a fainter pill that fades in and out. It uses its own timer like the rings, and advances by at most `NAV_MAX_STEP` per frame: painting a page for the first time blocks the main thread for up to 0.1 seconds, and following the clock made the pill jump to the end (found in real testing, 2026-12-25). The diagnostics window isn't glass. The widget panel becomes dark glass (`theme.GLASS_METRICS`, `theme.GLASS` colors, the same in both themes) that blurs and bends what is behind the widget; the content is unchanged. **On a mostly bright background the widget and the hover card become bright glass** with dark text and the black logos (`theme.GLASS_BRIGHT`, added 2026-12-26, maintainer's choice from previews: on a white desktop the dark glass looked like a black block, and only making it lighter gave gray, because white text needs a dark background). `glass.is_bright` decides on the glass thread, for each window on its own: bright from `bright_on` (75%) of the area, back to dark below `bright_off` (55%), so it doesn't flicker in between; half bright, half dark stays dark. The glass fades over `bright_ms`, while text and logos switch at once halfway, because blended text colors would vanish against the glass; a window that just appears starts with the right one. The bright glass is slightly gray with a shaded edge (`bright_tint`, `bright_shade`): almost clear, it could hardly be found on a pale wallpaper (found in real testing, 2026-12-26). Its outer edge, where no text is, gets almost no gray and no brightening, and what is bent there is strengthened (`bright_lens`): otherwise the refraction was washed out (`test_bright_glass_shows_the_bent_background_at_its_edge`, 2026-12-26). The edge glow is dark and fainter there (`GLOW_BRIGHT`), because white can't be seen on white. The dashboard's lists and the blur fallback always stay dark. Capturing and drawing run on a background thread, only while the widget, the hover card or one of the dashboard's lists and menus is visible; on any failure Windows blurs the background instead (`platform/blur.py`, `theme.BLUR_TINT`), and if that fails too (Windows 10, transparency effects off) the normal background stays. Each time the widget is shown the glass is tried again. One capture thread, shared by the widget, the hover card and the dashboard's lists and menus, lives as long as the glass is on and pauses while they are hidden; each window has its own capture, and all of them are closed together at the end, because closing one makes the others fail: closing it on hide and starting a new one on show let two threads use the Magnification API at once, and after that every capture failed until the app restarted (found in real testing, 2026-12-25). While the mouse is over the widget the edge glows white (`theme.GLOW_*`, `painter.paint_glow`: bright at the edge and fading fast inward, so it can be bright without reaching the text; made brighter on 2026-12-26; fading over 160 ms, drawn inward so the window keeps its size), brighter while dragging; this replaces the blue drag outline (maintainer's choice, 2026-12-25). **Changing the order of the services** (added 2026-12-26, maintainer's idea; glass only, both layouts and directions) lets the widget's columns flow to their new places (`ui/widget/swap.py`, `theme.SWAP_*`): each moving column becomes a drop, close drops melt together through a neck, and columns that pass each other shrink and take the upper and lower half (left and right when upright), so contents and logos never cover each other and are never faded. Another change halfway continues from there; turning a service on or off, hiding or switching layouts puts the columns in place at once. The dashboard only rearranges its cards then, without recalculating them (`_arrange_usage`). The Usage page's cards flow too (`settings_dialog/card_flow.py`, `theme.CARD_*`): the real cards take their new places at once, and an opaque overlay plays their pictures until the end. They pass each other like the widget's columns (the first version, two full-size cards sliding over each other while one faded, was rejected by the maintainer, 2026-12-26): each card shrinks to `CARD_SMALL` and keeps to its own right, so two cards pass one above the other, or side by side when they change rows. Cards are taller than the window, so only the visible part of a card moves, cards out of sight wait just outside the edge, and the passing is pulled into sight; scrolling puts the cards in place at once. Only when several cards still cover each other does the lower one fade. The melted shape is drawn by growing the cards, joining them and erasing the extra edge: shrinking the path with `QPainterPath` took 0.1 seconds a frame. Unmoved cards take no part: they stay in the picture behind the moving ones and must look exactly the same in every frame, except where a drop passes over them (before, they faded to dark glass when another card came near; `test_cards_that_stay_look_the_same_while_others_move`, 2026-12-26). Cards sliding sideways at full size were tried too, and the maintainer went back to this version (2026-12-26). Never call `screen()` on a widget that is deleted soon: Python's `QScreen` object dies with it (found in real testing, 2026-12-26). Every glow layer strokes the whole outline, so keep `SWAP_GLOW_SIZE` and the number of outline points low: five layers over 500 points took 14 ms a frame. Empty bar segments aren't filled: the glass shows through a thin white edge (`Palette.seg_edge`, glass only), because a black fill vanished on dark backgrounds and stood out on bright ones (maintainer's choice). Hiding keeps the last glass image, so showing the widget again doesn't flash the plain background. The capture must start only after the window is really on screen, otherwise the widget captures itself. After changing a glass value or color, `tests/windows_only/test_glass_contrast.py` and `test_glass_dashboard_text_is_readable_on_white`, `test_glass_panes_keep_text_readable` must still pass (text contrast ≥ 4.5)

**Window attributes**

- `Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool`
- `WA_TranslucentBackground`, `WA_ShowWithoutActivating`, plus `WS_EX_NOACTIVATE` added via ctypes
- Every 2 seconds, and each time the widget is shown, call `SetWindowPos(HWND_TOPMOST, … SWP_NOACTIVATE|SWP_NOMOVE|SWP_NOSIZE)` again, because clicking the taskbar puts it above the widget. When another topmost window overlaps the widget from above (a menu or flyout of Windows or another app), the widget only goes directly below it (`topmost._popup_above`; taskbars, cloaked and click-through windows don't count): raising it to the top covered every menu but its own after 2 seconds (found in real testing, 2026-12-25). The price: another always-on-top window placed over the widget stays over it
- The position is saved as "screen name + coordinates relative to that screen's work area"; if the screen is gone or the position is off screen, fall back to the default position on the primary screen (bottom right of the work area, 8 px from the edges)

### 3.8 Internationalization (added 2026-10-30)

- Languages: Traditional Chinese (`zh-TW`), English (`en`)
- The `language` setting: `"system"` (default; follows the Windows display language: any `zh*` → Traditional Chinese, anything else → English), `"zh-TW"`, `"en"`; a "Language" drop-down under Settings "General → Widget", applied immediately
- **The whole UI switches together**: widget (countdowns, full, not signed in…), hover card, tray tooltip and menu, Windows notifications, Settings window
- Translation tables live in `core/i18n.py`: one `{key: text}` dict per language, looked up with `t(lang, key, **params)`; tests guarantee both languages have exactly the same keys and `{params}`
- Time formats by language: Chinese 「2時13分」「4天3時」「滿 · 20:15 重置」; English "2h 13m", "4d 3h", "Full · resets 20:15"
- Errors: `PollError` carries a `reason` (`ErrReason`, for example no token, expired, HTTP 401), and the UI shows text for that reason in the current language; `message` stays in Chinese and is for logs only
- Sources: `source_label` is a code (`desktop`, `cli`, `codex_cli`, `antigravity`, `grok_build`) that the UI translates (「桌面版」/ "Desktop app", and so on)
- `diagnose` output (added 2026-11-04): uses the same tables (`diag_*` keys). Language: `--lang zh-TW|en` (terminal use; the app's diagnostics window always uses the current UI language) > `language` in `settings.json` (read only, never rewritten) > the Windows display language (`platform/ui_language.py`, no Qt). In Chinese an API error prints `PollError.message` as before; in English it prints the text for its `reason`
- Not translated: logs (including `diagnose --debug`), code comments

### 3.9 Releases and update check (added 2026-10-30)

**Release workflow (`.github/workflows/release.yml`)**

- Trigger: pushing a tag matching `v*.*.*` (for example `v1.2.0`)
- Steps (`windows-latest`): the tag version must equal `__version__` in `src/usage_monitor/__init__.py` (fail otherwise) → `check.ps1` passes → `build.ps1` builds → generate `SHA256SUMS.txt` → create a GitHub Release with `ClaudeUsageTracker-vX.Y.Z.exe`, `THIRD_PARTY_LICENSES.txt` and `SHA256SUMS.txt` (no separate diagnostics exe since 2026-11-04, ADR 0006); the notes come from the matching section of `CHANGELOG.md`
- `THIRD_PARTY_LICENSES.txt` (added 2026-10-31): generated by `scripts/third_party_licenses.py` during `build.ps1` from the packages installed at that moment. Contents: Python; PySide6/shiboken6/Qt (LGPL-3.0 notice + where to get the source); the full license texts of requests, urllib3, idna, charset-normalizer, certifi, truststore, cryptography, cffi and the other dependencies; the Lobe Icons license with a trademark notice (the ring layout's logos), and the full LGPL-3.0/GPL-3.0 texts (`assets/licenses/`, from gnu.org). Qt modules excluded by `build.ps1` (PySide6-Addons and others) are not listed
- Tags containing `-` (for example `v1.2.0-beta.1`) are marked as pre-releases
- Steps to release (also in the README): update `__version__` → update `CHANGELOG.md` → commit → `git tag v1.2.0` → `git push --tags`

**Update check (`services/update_check.py`)**

- API: `GET https://api.github.com/repos/kdwjzh/windows-claude-tracker/releases/latest` with headers `Accept: application/vnd.github+json` and `User-Agent: windows-claude-tracker/<version>`; **no token of any kind**
- The repo owner and name live only in `core/app_info.py` (`REPO_OWNER`, `REPO_NAME`, `RELEASES_URL`); a rename only touches that file
- Strip the `v` from `tag_name` and compare with SemVer; ignore pre-releases and drafts; only a newer version counts as an update
- When: once 30 seconds after start, then every 24 hours, and immediately when "Check for updates" is pressed on the About page or chosen in the widget or tray menu (which also opens About); `update_check.enabled` defaults to `true`, and when it's `false` only those manual checks run
- "Skip this version": stored in `update_check.skipped_version`; that version isn't reminded again, newer versions still are
- Errors: 404 (no Release yet or the API is temporarily unavailable), 403/429 (API rate limit) and network errors → status "Can't check right now", **no notification and no error icon**, a debug log entry only
- When a new version exists: an extra tray menu item + blue dot (§3.7); the Windows notification appears when it's first found and then **about once a day** (at most every 23 hours, checked with `update_check.notified_version` + `notified_at`) until the user updates or skips that version (revised 2026-11-06; previously once per version)
- "Download" opens the Release page (`html_url`)
- The notification click and the tray item open Settings → About (revised 2026-11-05)

**Update now (`services/self_update.py`, `platform/relaunch.py`, added 2026-11-05, ADR 0007)**

- Shown only in the packaged exe (`sys.frozen`), when the release has `ClaudeUsageTracker-vX.Y.Z.exe` and `SHA256SUMS.txt` among its `assets[]`; their `browser_download_url` must start with `https://github.com/kdwjzh/windows-claude-tracker/releases/download/` (`app_info.DOWNLOAD_PREFIX`), otherwise they're ignored. Running from source only offers "Download"
- On press (background thread): download `SHA256SUMS.txt`, then the exe; redirects are followed by hand (at most 5), only over https to `github.com` and `*.githubusercontent.com`; the shared `RequestsTransport` still never follows redirects. The SHA-256 is checked in memory before anything is written; then the file is written as `<name>.download` in the running exe's folder and renamed to `ClaudeUsageTracker-vX.Y.Z.exe`
- While downloading, the About status shows the exe's percentage (`Transport.get(on_progress=…)` streams 200 responses in 64 KiB chunks; added 2026-11-06). After the check passes it shows 「正在啟動 v…」/ "Starting v…" and waits 100 ms so that text is drawn before starting the new exe
- Then (main thread): start the new exe with `--replaced <old exe path>` (`CREATE_NO_WINDOW`, `PYINSTALLER_RESET_ENVIRONMENT=1` so the new onefile exe unpacks on its own), and quit
- The new exe waits up to 15 seconds for the single-instance mutex, then (background thread) deletes the old exe: only when it's in the same folder, isn't itself and its name matches `ClaudeUsageTracker*.exe`; retries for about 10 seconds while the file is locked, and only logs when it can't. `autostart.sync_command()` already points "Start with Windows" at the new exe
- Once running, the new exe shows one notification 「用量監控已更新到 vX.Y.Z」/ "Usage Monitor updated to vX.Y.Z" (clicking it opens About); only when started with `--replaced` from the packaged exe, so only after a successful update (added 2026-11-06)
- Any failure (no assets, network, HTTP error, checksum, unwritable folder, can't start the new exe) shows 「更新失敗，請按「前往下載」手動更新」/ "Update failed. Use Download to update by hand" and keeps the old version running; details go to the log
- All UI text ("Version … is available", "You're up to date", "Can't check right now" and so on) goes through `t()` in `core/i18n.py`, in both languages (§3.8)

### 3.10 Antigravity (added 2026-11-23, ADR 0009)

Details in `docs/algorithms.md` §7.

- Source: the newest `%USERPROFILE%\.gemini\antigravity\daemon\hub_*.json` whose `pid` is still running (`httpPort`, `csrfToken`); a crashed Antigravity leaves its file behind. Antigravity 2.34.0 no longer puts the csrf token on the language server's command line, so never scan processes for it
- Calls `POST http://127.0.0.1:<httpPort>/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary` (and `GetUserStatus` for the plan) with `X-Codeium-Csrf-Token`, body `{"forceRefresh": true}` for the quota and `{}` for the plan. Without `forceRefresh` the language server only returns its own cached numbers, so a double-click showed old usage (found in real testing, 2026-12-30). **Never** use Antigravity's Google sign-in or Google's cloud quota API: that needs the refresh token (§5.1 rule 3)
- `remainingFraction` is what's **left** (0–1); missing with a future `resetTime` means fully used
- `Usage.session` / `long` = the highest `5h` / `weekly` bucket across groups; every bucket goes into `Usage.scoped`, labeled 「Gem」 (Gemini), 「C/G」 (Claude and GPT), otherwise the first word of the group name, with ` 5h` / ` 7d` appended when any 5h bucket exists (maintainer's choice of labels)
- Plan: only `userStatus.userTier.id` `g1-<plan>-tier` (→ "Plus", "Pro", "Ultra Lite"); `planInfo.planName` is wrong (a Plus account says "Pro"); the email and name in that response are never read
- Not running → `AUTH` / `NOT_RUNNING` (quiet, like the Claude Free plan); the credential signature is the hub files, so polling resumes when Antigravity starts
- **Only while Antigravity is running** (maintainer's choice, 2026-11-23): no fallback to the Google token in the Credential Manager, even before it expires (ADR 0009)

### 3.11 Grok Build (added 2026-12-18, ADR 0012)

Details in `docs/algorithms.md` §8.

Grok Build is Cursor renamed; the app still uses Cursor's folders and hosts.

- Token: `%APPDATA%\Cursor\User\globalStorage\state.vscdb` (SQLite, opened read only), row `cursorAuth/accessToken` of `ItemTable`. A value starting with `cursor-safe-storage:v1:` is base64 of OSCrypt `v10` data, decrypted with `os_crypt.encrypted_key` from `%APPDATA%\Cursor\Local State` (same steps as §3.2); any other value is the JWT itself. When the database is locked, copy it to a temporary file, read the copy and delete it. `cursorAuth/refreshToken` is never read (§5.1 rule 3); the JWT's `exp` past → `AUTH` (expired), paused until the stored value changes (Grok Build renews it)
- Usage: `POST https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage`, headers `Authorization: Bearer <token>`, `Content-Type: application/json`, `Connect-Protocol-Version: 1`, body `{}`
  - `planUsage.totalPercentUsed` (0–100) → `Usage.long`, resetting at `billingCycleEnd` (epoch milliseconds, a string or a number); no short window (`Usage.session` unavailable)
  - `planUsage.autoPercentUsed` / `apiPercentUsed` → `Usage.scoped`, labeled 「Auto」 / 「API」, same reset time (hover card only)
  - Label: `billingCycleEnd − billingCycleStart` of 28 days or more → `30d` (the cycle is monthly, 28–31 days, so the label doesn't change every month; maintainer's choice, 2026-12-18); shorter cycles use `core/windows.label_for_seconds`
  - The reset time is shown in local time like every other service, so it can fall on the day after the date in Grok Build's own panel (for example 2027-01-04 18:10 UTC is 1/5 02:10 in Taiwan; maintainer's choice, 2026-12-18)
  - `enabled: false`, or no `planUsage` percentage at all → format error (transient)
- Plan: `POST …/DashboardService/GetSandUsageStatus` (same headers and body) at start, when the token changes and every 24 hours; only `cursorPlanName` is read (「Free」, 「Pro」…) into `Usage.plan`; a failure only leaves the badge empty (retried after 1 hour). Account details are never read
- Unified plans (untested): when `GetSandUsageStatus` reports `nextResetTimestampUtc` and `includedLimitZero` isn't `true`, it is called on every poll instead and its `usagePercent` (missing = 0%: Connect JSON omits zero values) / `nextResetTimestampUtc` (`currentPeriodStart` for the label) become `Usage.long`; when `GetCurrentPeriodUsage` has no usage at all (format error), `GetSandUsageStatus` is asked before the poll fails
- Display name 「Grok Build」 (both languages), `source_label` `grok_build`, title color purple `#b48cff` / light `#7a4fd6` (§3.7)
- Not used: `cursor.com/api/usage-summary` (cookie `WorkosCursorSessionToken`), the Grok CLI billing API (ADR 0012)

---

## 4. Architecture

### 4.1 Directory layout

Principle: **split files by responsibility, not by size**. Each file has one reason to change; things that change together live together. No catch-all `utils.py`.

```
windows_Claude-usage-monitor/
├─ CLAUDE.md
├─ CHANGELOG.md
├─ README.md                   English
├─ README.zh-TW.md             Traditional Chinese (each README links to the other at the top)
├─ LICENSE                     MIT
├─ SECURITY.md                 how to report security problems privately
├─ CONTRIBUTING.md             setup, checks and rules for contributors (points to this file)
├─ pyproject.toml              dependencies; ruff, pyright, pytest, import-linter config
├─ .pre-commit-config.yaml
├─ .github/workflows/ci.yml    ubuntu: ruff, pyright, lint-imports, pure-logic tests; windows: windows_only and pytest-qt tests
├─ .github/workflows/release.yml  on a pushed vX.Y.Z tag: build and create a GitHub Release (§3.9)
├─ .github/ISSUE_TEMPLATE/     bug report and feature request forms; blank issues off, security link to SECURITY.md
├─ scripts/
│  ├─ check.ps1                runs every check (must pass before finishing any work)
│  ├─ build.ps1                PyInstaller build of the single exe (+ generates THIRD_PARTY_LICENSES.txt)
│  ├─ version_info.py          exe file version info
│  ├─ release_notes.py         verifies the tag version, extracts the CHANGELOG section
│  ├─ check_private_words.py   pre-commit: blocks words listed in .git/info/private-words (local only, never pushed)
│  └─ third_party_licenses.py  generates THIRD_PARTY_LICENSES.txt (§3.9)
├─ assets/
│  ├─ app.ico                  app icon (from the maintainer, 9 sizes from 16 to 256 px; not generated by code)
│  ├─ licenses/                full LGPL-3.0 and GPL-3.0 texts and the Lobe Icons license (included in THIRD_PARTY_LICENSES.txt)
│  └─ logos/                   service logos for the ring layout, unmodified from Lobe Icons (§3.7)
├─ docs/
│  ├─ algorithms.md            algorithm reference: token sources, desktop decryption, API formats, error classification
│  ├─ design/                  UI designs (the 5 v1 PNGs, see §3.7)
│  ├─ images/                  widget screenshots used by the READMEs
│  └─ decisions/               architecture decision records (ADRs), one decision per file
├─ src/usage_monitor/
│  ├─ __main__.py              entry point: python -m usage_monitor (sets the AppUserModelID first)
│  ├─ bootstrap.py             composition root: creates and wires every object (the only place that knows "everything")
│  │
│  ├─ core/                    ① pure logic: no I/O, no Qt / requests / ctypes imports
│  │  ├─ app_info.py           app name, AppUserModelID, REPO_OWNER / REPO_NAME / RELEASES_URL
│  │  ├─ semver.py             version parsing and comparison (pure functions)
│  │  ├─ models.py             Window, Usage, ProviderState
│  │  ├─ errors.py             ErrKind, PollError
│  │  ├─ interfaces.py         Protocols for Provider, CredentialSource, Transport, Clock
│  │  ├─ levels.py             percentage → level (ok / warn / crit); the 70/90 thresholds live only here
│  │  ├─ timefmt.py            countdown text 「2時13分」/ "2h 13m", reset times (per language)
│  │  ├─ i18n.py               Lang, language detection, translation tables and t() (§3.8)
│  │  ├─ json_access.py        tolerant JSON field access for undocumented APIs (None on missing or wrong type)
│  │  └─ windows.py            limit_window_seconds → labels "5h / 7d / 30d"
│  │
│  ├─ providers/               ② one folder per service; services never import each other
│  │  ├─ registry.py           list of registered services
│  │  ├─ claude/
│  │  │  ├─ provider.py        ClaudeProvider: credentials → api → parse
│  │  │  ├─ api.py             HTTP calls (through Transport)
│  │  │  ├─ parse.py           response JSON / headers → Usage (pure functions)
│  │  │  └─ credentials/
│  │  │     ├─ cli.py          CliCredentialSource
│  │  │     ├─ desktop.py      DesktopCredentialSource (decryption, token selection)
│  │  │     ├─ desktop_paths.py  desktop candidate path rules (if the paths move again, only this changes)
│  │  │     └─ scopes.py       entry_scopes(), select_token() (pure functions)
│  │  ├─ codex/
│  │  │  ├─ provider.py
│  │  │  ├─ api.py
│  │  │  ├─ parse.py
│  │  │  └─ credentials.py
│  │  ├─ antigravity/        local language server (§3.10)
│  │  │  ├─ provider.py
│  │  │  ├─ hub.py           finds the running server from hub_*.json
│  │  │  ├─ api.py
│  │  │  └─ parse.py
│  │  └─ grok_build/         Cursor's stored token + DashboardService RPCs (§3.11)
│  │     ├─ provider.py
│  │     ├─ credentials.py   reads and decrypts the token from state.vscdb
│  │     ├─ api.py
│  │     └─ parse.py
│  │
│  ├─ platform/                ② Windows adapter layer: every ctypes / winreg call lives here
│  │  ├─ paths.py              APPDATA / LOCALAPPDATA / USERPROFILE, location of assets/app.ico and assets/logos (including the packaged build)
│  │  ├─ app_identity.py       SetCurrentProcessExplicitAppUserModelID (failures are only logged)
│  │  ├─ oscrypt.py            DPAPI + AES-GCM
│  │  ├─ http.py               RequestsTransport (implements Transport)
│  │  ├─ clock.py              SystemClock (implements Clock)
│  │  ├─ cli_refresh.py        runs `claude -p . --no-session-persistence` to refresh an expired CLI token (off by default)
│  │  ├─ launch.py             opens files, folders and URLs with the default program
│  │  ├─ autostart.py
│  │  ├─ relaunch.py           "Update now" handover: start the new exe, delete the replaced one (ADR 0007)
│  │  ├─ single_instance.py
│  │  ├─ hotkey.py             RegisterHotKey
│  │  ├─ fullscreen.py         whether the foreground window is full screen
│  │  ├─ backdrop.py           captures the screen behind a window for the glass background (ADR 0013)
│  │  ├─ blur.py               blurs what is behind a window: the fallback for the glass background, and the dashboard's acrylic (ADR 0013)
│  │  ├─ power.py              recognizes the resume-from-sleep message (WM_POWERBROADCAST)
│  │  ├─ process.py            whether a pid is still running (stale Antigravity hub files)
│  │  ├─ ui_language.py        Windows display language without Qt (for diagnose)
│  │  └─ topmost.py            WS_EX_NOACTIVATE, re-assert TOPMOST, cloak a window while it paints
│  │
│  ├─ services/                ③ application logic: no Qt imports, testable on Linux
│  │  ├─ scheduler.py          independent polling, backoff and auth pause per service
│  │  ├─ state_store.py        holds each service's ProviderState and notifies subscribers on change
│  │  ├─ subscribers.py        subscriber list where one failing subscriber doesn't stop the others
│  │  ├─ update_check.py       queries the latest GitHub Release (through Transport) and produces UpdateState
│  │  ├─ self_update.py        "Update now": downloads the new exe and SHA256SUMS.txt, verifies, writes next to the old exe
│  │  ├─ history.py            usage history in sqlite3 (subscribes to StateStore)
│  │  ├─ settings/
│  │  │  ├─ schema.py          Settings dataclass + defaults + validation
│  │  │  ├─ migrations.py      v1 → v2 → … migration functions
│  │  │  └─ store.py           reads/writes settings.json (atomic writes)
│  │  └─ logging_setup.py      log setup + token-masking filter
│  │
│  ├─ ui/                      ④ UI: reads only ViewModels, never touches providers directly
│  │  ├─ theme.py              every color and size constant (the §3.7 values live only here)
│  │  ├─ viewmodel.py          ProviderState → WidgetVM / TrayVM (pure functions, testable)
│  │  ├─ usage_vm.py           usage history → Usage page cards, charts and column count (pure functions, testable)
│  │  ├─ bridge.py             turns services callbacks into Qt signals delivered on the main thread
│  │  ├─ controller.py         wires widget, tray, hover card, settings and scheduler together (main thread)
│  │  ├─ widget/
│  │  │  ├─ widget.py          the widget window (event handling)
│  │  │  ├─ painter.py         draws from WidgetVM
│  │  │  ├─ rings.py           draws the ring layout from WidgetVM (ADR 0014)
│  │  │  ├─ glass.py           glass background: background thread + OpenGL shader (ADR 0013)
│  │  │  ├─ liquid.py          shapes of the hover card growing out of the widget and of the side bar's flowing pill (pure functions)
│  │  │  ├─ swap.py            columns flowing to their new order as melting drops (pure functions)
│  │  │  ├─ placement.py       snapping, position restore (pure functions)
│  │  │  └─ menu.py            context menu
│  │  ├─ tray/
│  │  │  ├─ tray.py
│  │  │  └─ icon.py            draws the icon from TrayVM
│  │  ├─ hovercard.py
│  │  ├─ diagnose_window.py    diagnostics window (runs the injected report function on a background thread)
│  │  └─ settings_dialog/      Settings window (dashboard): dialog.py is the window, style.py its stylesheet, widgets.py its shared controls; charts.py, usage_page.py and usage_grid.py draw the Usage page, layout_sample.py the widget layout samples, glass_panes.py the glass style, flow.py its movement, card_flow.py the Usage cards flowing to a new order
│  │
│  └─ diagnose.py              diagnostics checks (Claude only; other services: --poll): report_text() for the app window, main() for python -m (+ --dump-response)
└─ tests/
   ├─ fixtures/                anonymized API response samples (no tokens); history/ holds real usage history (times and percentages only)
   ├─ fakes.py                 FakeTransport, FakeClock, FakeProvider, FakeCredentialSource
   ├─ core/                    mirrors the src layout
   ├─ platform/
   ├─ providers/
   ├─ services/
   ├─ ui/                      viewmodel and placement unit tests + pytest-qt smoke tests
   └─ windows_only/            tests that need real Windows, marked @pytest.mark.windows
```

### 4.2 Dependency direction (the most important rule)

```
ui  ──▶  services  ──▶  providers  ──▶  core
                 ╲          │            ▲
                  ╲         ▼            │
                   ╲──▶  platform  ──────┘
bootstrap.py: the only place allowed to import every layer
```

- Arrows only point right and down: **a lower layer never knows an upper layer exists**
- `core` imports no other package of this project, and never `PySide6`, `requests`, `ctypes` or `winreg`
- `providers` and `services` never import `PySide6`; the service packages (`providers.claude`, `providers.codex`, `providers.antigravity`, `providers.grok_build`) never import each other
- `ui` never imports `providers` or `platform.http`: the UI gets data only through ViewModels
- These rules are import-linter contracts in `pyproject.toml`; **breaking one fails the checks**

The effect:

| What you want to change | Only touch | Unaffected |
| --- | --- | --- |
| Claude Desktop moves its folder again | `providers/claude/credentials/desktop_paths.py` | Codex, scheduling, UI |
| The Anthropic API response format changes | `providers/claude/parse.py` + fixture | Everything else |
| The color threshold moves from 70 to 75 | `core/levels.py` | Everything else (widget and tray change together) |
| Widget look tweaks | `ui/theme.py`, `ui/widget/painter.py` | Data fetching, scheduling |
| Add a service (for example Copilot) | Add `providers/copilot/` + one registration line in `registry.py` + add it to the "各服務互不依賴" independence contract in `pyproject.toml` (missed for Antigravity until a docs review, 2026-11-23) + ask the maintainer for its title color (§3.7) + a logo in `assets/logos/` (optional, §3.7) | Existing services and UI code |

### 4.3 Extension points (interfaces in `core/interfaces.py`)

```python
class Provider(Protocol):
    id: str  # "claude", "codex", "antigravity", "grok_build"
    display_name: str  # name shown on the widget

    def poll(self) -> Usage: ...  # raises PollError on failure
    def credential_signature(self) -> str: ...
    def source_label(self) -> str | None: ...


class CredentialSource(Protocol):
    name: str  # source code such as "cli", "desktop"

    def read(self) -> Token | None: ...  # returns None on failure, never raises
    def signature(self) -> str: ...


class Transport(Protocol):
    def get(
        self,
        url: str,
        headers: Mapping[str, str],
        timeout: float,
        on_progress: Progress | None = None,  # (received bytes, total or None); 200 responses only
    ) -> Response: ...
    def post(self, url: str, headers: Mapping[str, str], json: Any, timeout: float) -> Response: ...


class Clock(Protocol):
    def now(self) -> datetime: ...  # UTC aware
```

- `ClaudeProvider` takes an ordered list of `CredentialSource`s to try: supporting a new path only means adding a `CredentialSource` to the list
- Everything that needs the time goes through `Clock`; tests use `FakeClock` with a fixed time so countdowns and scheduling are testable
- Every network call goes through `Transport`; tests use `FakeTransport` returning JSON from `tests/fixtures/`

### 4.4 Data flow

```
Scheduler (background thread)
  └─ for each Provider: poll() → success: Usage / failure: PollError
       └─ StateStore.update(ProviderState) → notify subscribers
            └─ ui/bridge.py: turned into a Qt signal (back on the main thread)
                 └─ viewmodel.build(states, settings, clock) → WidgetVM / TrayVM
                      └─ widget / tray redraw from the VM
```

---

## 5. Rules

### 5.1 Security

1. **Tokens never touch disk**: not in logs, files, caches, exception messages or tooltips. The masking filter covers `sk-ant-…`, `Bearer …` and JWTs (`eyJ…`). `diagnose` prints only masked tokens (first 14 + last 4 characters). `tests/fixtures/` must never contain real tokens.
2. **Read only**: never modify any Claude, Codex, Antigravity or Grok Build file.
   The usage history (`history.db`) stores only service ids, percentages and times: never tokens, account ids or anything else.
3. **Never use the refresh token**.
4. Tokens are sent only to `api.anthropic.com`, `chatgpt.com` and (Grok Build) `api2.cursor.sh`; Antigravity's csrf token only to `127.0.0.1`, never through a proxy (`platform/http.py` enforces both). Of the Claude profile API (§3.3) only the two plan fields are read; account details in it are never logged or stored. The update check connects only to `api.github.com`; "Update now" downloads only this repo's release assets from `github.com` and the `*.githubusercontent.com` hosts it redirects to (redirects followed by hand, each hop checked); neither sends any token, account or usage data.
   The glass background (§3.7) reads the screen pixels behind the widget, the hover card and the dashboard's drop-down lists and menus, only while they are shown: they stay in memory and are never written to disk, logged or sent anywhere.

### 5.2 Stability

5. Every network request runs on a background thread with a 30-second timeout.
6. Desktop path rules may only live in `desktop_paths.py`.
7. File-read and decryption failures always return `None` and write a debug log entry.
8. **Error isolation**: any exception from a service (including unexpected ones) only affects that service's own `ProviderState`; the Scheduler must catch and log it, must not let the polling thread die, and must not affect other services.
9. **The UI never crashes on data**: `viewmodel` has a display for every missing field (for example `—`); drawing code makes no assumptions about the data.
10. External programs always run with `creationflags=0x08000000` (`CREATE_NO_WINDOW`) and a timeout.
11. Internal times are always UTC-aware `datetime`s, converted to local time only in `viewmodel` / `timefmt`.
12. These APIs are undocumented; parsing must tolerate missing fields.
13. Qt objects are used only on the main thread; background data always arrives through the signals in `ui/bridge.py`.
14. The widget must never steal focus.
15. Quitting always goes through `bootstrap.quit_app()`, which calls `app.exit(0)`, **never `app.quit()`**: `quit()` first asks every window to close, and the dashboard and diagnostics window only hide when closed, so depending on Qt's window order the quit was sometimes cancelled ("Update now" then left the old version running). Cleanup runs in `main()`'s `finally` block (`tests/ui/test_quit.py`, fixed 2026-11-06)

### 5.3 Testing strategy

| Layer | What to test | How |
| --- | --- | --- |
| `core` | Level thresholds, countdown formats, period labels | Plain unit tests, coverage target ≥ 95% |
| `providers` | Parsing, scope selection, path scanning, error classification | `FakeTransport` + `tests/fixtures/*.json`; desktop decryption uses fake data encrypted with a key generated in the test; path scanning uses `tmp_path` |
| `services` | Backoff, Retry-After, auth pause and resume, stale, early poll at reset, error isolation, settings migration | `FakeProvider` + `FakeClock`, no real waiting |
| `ui/viewmodel` | The VM for each state (the 8 states of §3.7 artboard 2) | **Golden tests**: fixed ProviderState input compared against the expected VM |
| `ui` windows | Can be created, redraws from a VM, doesn't raise | `pytest-qt`, `QT_QPA_PLATFORM=offscreen` |
| `windows_only` | DPAPI, registry, hotkeys, real desktop tokens | `@pytest.mark.windows`, Windows only; tests that need a signed-in account are also marked `@pytest.mark.live` and skipped by default |

Rules:

- **For every bug, first write a failing test that reproduces it, then fix it**; that test stays forever
- When an API response shows a new shape, save it (anonymized) as a new fixture and add a test: `python -m usage_monitor.diagnose --dump-response claude|codex|antigravity|grok_build` calls the usage API once and writes the anonymized JSON (IDs, emails, names and token-like strings → `<redacted>`) to `usage_<service>_<time>.json` in the current folder, plus the plan lookup (Claude profile, Antigravity `GetUserStatus`, Grok Build `GetSandUsageStatus`) to `plan_<service>_<time>.json` when one ran (Antigravity tier ids such as `g1-plus-tier` are kept: `parse_plan` reads only them; fixed 2026-12-15, it used to save only the last response, the plan); look it over before committing. Parsers log unknown non-null fields at debug level (`docs/algorithms.md` §4, §5); `tests/test_diagnose.py` checks every fixture is already anonymized
- Coverage threshold: `core` + `providers` + `services` combined ≥ 90%; CI fails below it

### 5.4 Tools and checks

`scripts/check.ps1` runs these in order, and everything must pass before work counts as done:

```powershell
ruff format --check .
ruff check .
pyright
lint-imports
pytest --cov=usage_monitor --cov-fail-under=90
```

- `pre-commit`: runs ruff, gitleaks (secret scanning) and `scripts/check_private_words.py` before each commit. gitleaks can't recognize names, so the maintainer's private words (real name, email) are listed one per line in `.git/info/private-words`, which is never pushed; without that file the check passes (CI, other contributors). Added 2026-12-04 after the maintainer's first name was found in comments already pushed
- CI (GitHub Actions) runs on pushes and PRs in two jobs: the pure-logic tests for `core` / `providers` / `services` / `viewmodel` on `ubuntu-latest` (starts and runs faster), and the `windows_only` and pytest-qt tests on `windows-latest`
- pyright: strict mode for `core`, `providers`, `services`; basic for `ui`
- **Qt test files**: the ubuntu job has no `libEGL`, so importing `PySide6.QtGui` there raises `ImportError`. A test file that imports PySide6 at module level must start with `pytest.importorskip("pytestqt")` and `pytest.importorskip("PySide6.QtGui", exc_type=ImportError)` (pytest 9 only skips a missing module by default), and mark its tests `qt`; it then runs only in the windows job. Missing this broke the ubuntu job from 2026-11-04 to 2026-11-06

### 5.5 Workflow for Claude Code

1. **One feature or one fix at a time**; finish it and pass the checks before starting the next
2. Before starting, say which files you'll change; **don't touch files outside that feature's scope**
3. When changing shared interfaces such as `core/models.py` or `core/interfaces.py`, update every implementation and test at the same time and note it in `CHANGELOG.md`
4. **Never change a test's expected values just to make it pass**, unless the behavior change is intentional; in that case, say so explicitly in your report
5. Wrap experimental features in a feature flag in the settings file, off by default
6. Write important decisions as `docs/decisions/NNNN-title.md` in English (context, decision, reasons, alternatives), for example `0001-adopt-v1-ui.md`, `0002-use-pyside6.md`
7. Update `CHANGELOG.md` (in English) after each feature; versions follow SemVer and live in `src/usage_monitor/__init__.py`
8. Always run `scripts/check.ps1` before finishing and include a summary of the result in your report
9. When the spec is unclear, ask the maintainer instead of assuming; once decided, write it straight into the relevant section
10. When README.md changes, update README.zh-TW.md to match

---

## 6. Feature overview

Progress and per-version details are in `CHANGELOG.md`.

| Stage | Content | Version |
| --- | --- | --- |
| 0 Tooling and skeleton | pyproject, ruff / pyright / import-linter, `check.ps1`, CI, ADRs 0001–0003 | v0.0.1 |
| 1 Claude core | CLI + desktop tokens (including the new `Claude-Data` path and OSCrypt v10 decryption), usage API, Messages fallback | v0.1.0 |
| 2 Diagnostics | `python -m usage_monitor.diagnose`: walks through token sources, decryption and API results step by step (tokens always masked); shown in a window inside the app since 2026-11-04 | v0.2.0 |
| 3 Services | Log masking, settings (schema / migration / atomic writes), independent scheduling and backoff per service | v0.3.0 |
| 4 Tray + widget | The design v1 floating widget, tray, hover card, drag snapping, shortcut, auto-hide in full screen | v0.4.0 |
| 5 Codex | Codex usage; windows classified and labeled by `limit_window_seconds` | v0.5.0 |
| 6 Settings window | General / Advanced / About, applied immediately | v0.6.0 |
| 6.5 Internationalization | Traditional Chinese + English, follows Windows by default; ADR 0004 | v0.7.0 |
| 7 CLI token refresh | Optional, off by default; lets `claude` refresh an expired CLI token | v0.8.0 |
| 8 Packaging and releases | PyInstaller build, GitHub Release created automatically from a pushed tag, update check | v0.9.0–v0.10.0 |
| 9 Taskbar embedding | Not done (ADR 0005) | — |
| 10 App icon and licenses | AppUserModelID + `assets/app.ico`, `THIRD_PARTY_LICENSES.txt`, disclaimer | v0.11.0 |
| 11 Public release | English docs, the repo made public with a clean history | v1.0.0 |
| 12 Dashboard and usage history | "Open dashboard", AI services to monitor, continuous bars, service name colors (v1.1.0–v1.3.0); usage history in `history.db` and the Usage page, tray icon following the service in use, sleep/resume refresh (v2.0.0) | v1.1.0–v2.0.0 |
| 13 Update now and single exe | Diagnostics inside the app, one exe per release (ADR 0006); "Update now" downloads, verifies and swaps the exe in place, with progress and an "updated" notification; daily new-version reminder (ADR 0007) | v2.0.0 |
| 14 Per-model limits and plans | Per-model weekly limits such as Fable in the hover card and tooltip (ADR 0008); plan badges (Pro, Max 5x, Plus, Free) next to the service names | v2.1.0 |
| 15 Antigravity | Antigravity quota from its local language server, grouped rows for the weekly-only plan, plan badge (ADR 0009); Claude Free accounts shown as unsupported | v2.2.0 |
| 16 Usage page redesign | Per-group history, pace chart and summary cards, heat map and 5-hour windows, period overlay, 1–3 columns, card order (ADR 0010); groups a plan change removed are dropped (v2.3.1) | v2.3.0–v2.3.1 |
| 17 Chart hover and one service order | Values under the mouse on the Usage page line charts; the widget, tray tooltip and Usage page share one service order (ADR 0011); today's date highlighted on the Usage page charts; "Check for updates" in the widget and tray menus | v2.4.0 |
| 18 Grok Build | Grok Build (formerly Cursor) usage from its own `GetCurrentPeriodUsage` RPC, Auto / API in the hover card, plan badge (ADR 0012) | v2.4.0 |
| 19 Glass style and ring layout | Optional glass background for the widget, hover card and dashboard (ADR 0013); optional ring layout with service logos, in a row or upright (ADR 0014); Appearance page; the widget stays below other menus | v2.5.0 |
| 20 Liquid glass | With the glass style: the hover card, lists, side bar, switches and order changes flow like a liquid, the whole dashboard is glass, bright glass on bright backgrounds (ADR 0013); the Usage page is recalculated only when needed | v2.6.0 |

### Possible future work

None.

---

## 7. References

- Change log: `CHANGELOG.md` (what each version did and which behavior changed)
- Architecture decisions: `docs/decisions/`
- UI designs: `docs/design/v1-*.png`
- Algorithm reference: `docs/algorithms.md`
