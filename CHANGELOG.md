# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [SemVer](https://semver.org/).

## [Unreleased]

## [2.7.0-beta.1] - 2027-01-01

A test version of v2.7.0. The update check doesn't offer it; for everyday use, take the latest regular release. Once v2.7.0 is out, Settings → About → "Update now" moves from this version to it.

### Added

- Claude's hover card shows what the weekly limit was used for, for example 「Code 42%」, 「聊天 6%」 (Chat) and 「Duet 1%」, each as a share of the weekly limit; anything at 0% is left out. The promotional dollar credit of Claude Duet isn't included, because the usage API the app reads doesn't report it

### Changed

- "Open dashboard" is now the first item of the widget's and the tray's menu, in bold, so it is easier to find
- The menus say "Refresh usage" instead of "Refresh now", so it is clear what is refreshed, and the "Double-click" hint next to it in the widget's menu has a frame
- The hover card's double-click hint is larger and brighter and has a frame

### Fixed

- Antigravity's usage is up to date after every refresh; before, a double-click or an automatic update could show old numbers for a while, because Antigravity answered with the ones it had stored

## [2.6.0] - 2026-12-26

The glass style now moves like a liquid and turns bright on bright backgrounds, and everything in the dashboard is glass. The normal style looks the same as before. Also fixes a new refresh interval not taking effect at once, and short freezes when changing settings. From v2.0.0, use Settings → About → "Update now".

### Added

- With the glass style, the hover card grows out of the widget like a drop of liquid: it rises from the service under the mouse, stretches a thin neck, breaks off and spreads into the card (0.6 seconds). The normal style shows the card at once, as before
- With the glass style, everything in the dashboard is glass with bright edges: cards, buttons, switches, drop-down lists, menus, layout samples and the confirmation before clearing the usage history. The glass flows like a liquid: in the side bar, between layout samples and view buttons, and in switches it glides to the new place, stretching on the way; between layout samples and view buttons it pours through a thin neck into the other box. Drop-down lists and menus grow out of their button like the hover card and flow back when they close, and a switch is a see-through piece of glass with blue light shining through it while on. The button, page, list item or switch under the mouse and the widget layout in use light up all around their edge
- With the glass style, changing the order of the services lets the widget's columns and the Usage page's cards flow to their new places: they become drops of glass that melt together, slip past each other and split again

### Changed

- With the glass style, the widget and its hover card turn into bright glass with dark text and a shaded edge when most of what is behind them is bright, such as a white desktop or a web page; before, they looked like a dark block there. On dark or mixed backgrounds nothing changes
- With the glass style, the rings of the ring layout glow in brighter colors, and the widget's edge is brighter under the mouse and while dragging
- The theme setting moved from General to Appearance, below the interface style; it is hidden while Glass is chosen, because Glass has its own colors

### Fixed

- Cards in one row of the Usage page always have the same height; sometimes one stayed shorter and its last chart was cut off
- A new refresh interval takes effect at once, counted from the last update; before, the app first waited for the old interval to pass, so changing 5 minutes to 1 minute seemed to do nothing
- The hover card has the same width for every service and a fitting place: with bars centered above the service under the mouse, with rings always centered above the widget (pushed inward at a screen edge)
- Changing a setting no longer freezes the dashboard for a moment: the Usage page was recalculated after every change, even while another page was open
- The "⋯" menu of the rightmost card on the Usage page no longer sticks out of the dashboard
- The Usage page's "5h windows" chart was drawn only in part when a window began before midnight but was first recorded after it, for example when the app was started past midnight

## [2.5.0] - 2026-12-25

Adds two optional looks for the widget: a small ring layout with one ring per service, lying down or standing upright at the side of the screen, and a glass style. Bars and the normal style stay the default. The widget no longer covers other menus. From v2.0.0, use Settings → About → "Update now".

### Added

- Ring layout for the widget: click its sample under Settings → Appearance → "Widget layout"; "Bars" stays the default. Each service is a ring with its logo in a small pill-shaped panel: the outer ring and the percentage are the 5-hour usage, the thin arc inside is the 7-day usage. The rings turn yellow at 70% and red at 90%; hover a ring for the reset times. The rings turn twice together when new data arrives. The panel can also stand upright: drag it past the left or right edge of the screen and hold it there for a moment (past the top or bottom edge lays it down again), or pick "Ring direction" in its right-click menu or under Settings → Appearance. Works with both interface styles and both themes (ADR 0014)
- Glass style: choose it under Settings → Appearance → "Interface style"; "Normal" stays the default. The widget and its hover card become dark glass that blurs what is behind it and bends it at the edges, and the widget's edge lights up under the mouse and while dragging. The dashboard gets a dark see-through background drawn by Windows (Windows 11 22H2 or later; gray while the window is inactive). For the widget and its hover card the app reads the part of the screen behind them; it stays in memory and is never saved or sent. When the PC can't draw it, they fall back to a plain blur, then to the normal background. The opacity setting is hidden while Glass is chosen (ADR 0013)

### Changed

- The widget's right-click menu can switch the widget layout; "Reset position" is now only in the tray menu
- Settings has a new Appearance page; the opacity slider moved there from General
- The exe's file description (Properties → Details) now names all four services instead of only Claude and Codex

### Fixed

- The widget no longer covers menus and flyouts of Windows and other apps (such as the desktop's right-click menu or the hidden tray icons) a moment after they open

## [2.4.0] - 2026-12-24

Adds Grok Build (formerly Cursor) as a fourth service, values under the mouse on the Usage page charts, and one shared order for the widget, tray tooltip and Usage page. Settings are migrated automatically. From v2.0.0, use Settings → About → "Update now".

### Added

- Usage page: hover the pace chart or the period overlay to see the values at that moment. A dashed line follows the mouse with a dot on each line, and a tooltip shows the time, usage and the even pace (plus an early reset, if any). On the overlay, the period line nearest the mouse lights up (bright orange, or a thicker blue for this period) and the others dim, and its row in the tooltip is shown in the same color, so overlapping end labels can be told apart
- Usage page: today's date is shown in bold blue in the heat map, the 5-hour window calendar and under the pace chart, so you can see at a glance which row and day is today
- Widget and tray menus: "Check for updates" opens Settings → About and checks for a new version at once, so you can update from there
- Grok Build (formerly Cursor) can be monitored: turn it on under "AI services to monitor". It shows the same "Included Usage" percentage as Grok Build's own "Plan & Usage" panel, in a `30d` row, with the Auto and API parts in the hover card and the plan (Free, Pro…) as a badge. The sign-in is read from Grok Build's own storage and sent only to `api2.cursor.sh` (ADR 0012)

### Changed

- The widget's columns and the tray tooltip now follow the same order as the Usage page cards: drag a card (or use its "⋯" menu) and the widget changes too. A service you turn on is added at the end. Your current card order carries over when you update (ADR 0011)
- Settings: `usage_order` is gone; the order lives in `providers` (settings version 4, migrated automatically)
- A full limit that resets 24 hours or more from now shows a countdown ("Full · 17d") on the widget and in the tray tooltip instead of only the reset time ("Full · resets 18:07"), which looked like it reset today
- Diagnostics: when a sign-in is invalid or rejected, the hint now names the service that failed ("open Grok Build and check you're signed in") instead of always pointing to Claude Desktop
- `python -m usage_monitor.diagnose --help`: `--dump-response` now says it also saves the plan response, matching what 2.3.1 writes

## [2.3.1] - 2026-12-15

Follows Google AI Plus losing its Claude/GPT group in Antigravity on 2026-11-30: the hover card and tray tooltip no longer repeat the remaining Gemini group, and the Usage page drops groups that are no longer reported. From v2.0.0, use Settings → About → "Update now".

### Fixed

- Usage page: an Antigravity group that is no longer reported (Google AI Plus lost the Claude/GPT group on 2026-11-30) no longer gets a 「Gem｜C/G」 button or becomes the default from old history. A group counts while it was recorded within one period of the newest record, so a group that is briefly missing, or Antigravity being closed for days, changes nothing
- Hover card and tray tooltip: when Antigravity reports a single weekly group (Google AI Plus now has only Gemini), it is the same as the 7d row and is no longer listed a second time as 「Gem」
- `python -m usage_monitor.diagnose --dump-response` saved only the last response, which was the plan lookup rather than the usage: it now writes the usage response to `usage_<service>_<time>.json` and the plan lookup to `plan_<service>_<time>.json`, and keeps Antigravity tier ids such as `g1-plus-tier`

## [2.3.0] - 2026-12-04

Redesigns the dashboard's Usage page around what you actually used: this period's pace, when you used it and hit the 5-hour limit, and how it compares with earlier periods, with early resets counted. Cards sit side by side and can be reordered. From v2.0.0, use Settings → About → "Update now".

### Added

- Drag a card's handle, or use its "⋯" menu, to reorder services on the Usage page. The order is saved and only affects the Usage page; the widget and tray keep their order
- On the Usage page, earlier periods are drawn on top of this one by actual usage (including early resets), so you can see whether you are ahead of last week. Antigravity cards with two or more quota groups get 「Gem｜C/G」 buttons to switch groups
- The Usage page shows this period's pace against an even pace, a projected run-out time (from the last 24 hours) and any early resets, plus three summary cards: times blocked by the 5-hour limit this period, usage at the same point last period, and how much of the long limit one full 5-hour window uses. Services with only a long period (for example a 30-day limit) get used this period, same point last period and the last 8 days instead (ADR 0010)
- An hour-by-hour heat map of the last 8 days on the Usage page: darker cells mean more of the long limit used, a red line marks time spent at the 5-hour limit, and each day's total turns yellow above an even daily share. Services with a 5-hour limit can switch it to a calendar of 5-hour windows, each filled green/yellow/red as its usage rose. Hover a cell or window for the details

### Changed

- The Usage page lays services out in 1–3 columns depending on the window width, and the dashboard opens wider (1100×600) so two fit side by side. Rows in each card have fixed heights so cards in one row line up
- Usage history also records per-group quotas (Antigravity groups, per-model weekly limits) so the Usage page can follow each group's own reset time (ADR 0010)

### Removed

- The Usage page's 5-hour line chart, per-period peak bars and average line: the new charts show the same things with early resets counted

## [2.2.0] - 2026-11-23

Adds Antigravity as a third service you can monitor, and explains Claude Free accounts instead of showing a sign-in error. From v2.0.0, use Settings → About → "Update now".

### Added

- **Antigravity** as a third service to monitor (off by default; turn it on under "AI services to monitor"). The app reads the quota from the language server that Antigravity runs on your own computer (`127.0.0.1`), found through the `hub_*.json` file Antigravity writes in `%USERPROFILE%\.gemini\antigravity\daemon\`; it never uses your Google sign-in. Its column is blue. With the free / Google AI Plus quota, which has only weekly limits per model group, the two rows show the groups: 「Gem」 (Gemini) and 「C/G」 (Claude and GPT). Plans with a 5-hour limit show 5h / 7d as usual (the highest group), and the hover card lists every group. The plan badge (「PLUS」, 「PRO」, 「ULTRA」) comes from the same local server. When Antigravity isn't open, the column says 「未開啟」 / "Not running" without a notification and picks up again once you open it (ADR 0009)

### Changed

- `ErrReason` has a new `FREE_PLAN` value; an `AUTH` error with `retry_after` now also resumes polling after that many seconds, not only when the credentials change
- `ErrReason` has a new `NOT_RUNNING` value, treated like `FREE_PLAN`: shown muted, no notification, no tray dot
- `RequestsTransport` now allows plain http to `127.0.0.1` only, sends Antigravity's local token (`X-Codeium-Csrf-Token`) nowhere else, and never sends loopback requests through a proxy
- The disclaimer (About page and READMEs) now also names Google and Antigravity
- `diagnose --dump-response` keeps `displayName` and `bucketId` values (quota group names, not account data)

### Fixed

- With a Claude Free account (for example in Claude Desktop), the widget showed "Sign-in rejected (HTTP 403)", a red dot and a sign-in notification, as if the sign-in were broken. Claude shows usage only for paid plans, so the usage API refuses Free accounts. The app now checks the plan on a 403 and, for Free, shows a 「FREE」 badge and a muted 「不支援」 / "Unsupported" with empty bars, explains it in the hover card, dashboard and diagnostics, and doesn't notify or add a tray dot. It checks again once a day (or when you sign in again), so upgrading to a paid plan starts tracking by itself

## [2.1.0] - 2026-11-13

Shows per-model weekly limits such as Fable and your plan (Pro, Max, Plus, Free) for each service. From v2.0.0, use Settings → About → "Update now".

### Added

- Per-model weekly limits such as Fable: the hover card shows one extra line per model (for example 「Fable 94% 今天 20:00 重置（1時00分後） · 最多用每週上限的 50%」), and the tray tooltip adds it when it fits in 127 characters. The widget keeps its two rows. Models are read from the usage API's `weekly_scoped` limits by name, so new ones appear without an app update. `python -m usage_monitor.diagnose` lists them too (ADR 0008)
- Your plan next to each service name on the widget, as a small outlined badge (for example Claude 「PRO」 / 「MAX 5x」, Codex 「PLUS」 / 「FREE」), and in the hover card title (「Claude · Pro」). The widget stays the same size: if the badge doesn't fit, it's left out. Codex's plan comes with every usage response; Claude's is read from the account profile API at start, when the sign-in changes and once a day (only the plan fields are read; the email and name in that response are ignored). If the plan can't be read, the badge is simply not shown

### Changed

- `Usage` has a new `scoped` tuple (default empty) and `Window` a new `share` field (default `None`); existing code and the Codex provider are unaffected
- `Usage` has a new `plan` field (default `None`), and `ColumnVM` a new `badge` field (default `None`)

## [2.0.0] - 2026-11-06

A big update: a Usage page with history charts, "Update now" inside the app, diagnostics in a window instead of a second exe, and a batch of fixes. Your settings carry over. Versions up to v1.3.0 don't have "Update now", so download this one by hand (quit the old version from the tray first); from v2.0.0 on, About → "Update now" does it for you.

### Added

- "Update now" in Settings → About: when a new version is out, the app downloads the new exe from GitHub Releases into the folder of the current exe, checks its SHA-256 against the release's `SHA256SUMS.txt`, starts it and quits; the new version deletes the old exe once the old one has exited and shows a "Usage Monitor updated to vX.Y.Z" notification (only after an update; clicking it opens About). While downloading, About shows the percentage ("Downloading vX.Y.Z… 45%"), then "Starting vX.Y.Z…" just before the switch, since the exe is about 50 MB and can take a minute. Nothing is downloaded until you press the button, the exe stays where you put it (no installer), and settings, usage history and "Start with Windows" carry over. Downloads come only from this repo's release assets on `github.com` / `*.githubusercontent.com`, without any token. If anything fails the old version keeps running and "Download" still opens the Release page. Only shown in the packaged exe (ADR 0007)
- `python -m usage_monitor.diagnose --dump-response claude` (or `codex`) calls the usage API once and saves the response as JSON with IDs, emails, names and token-like strings replaced by `<redacted>`, ready to add as a test fixture when the API changes shape. The parsers also log, at debug level, any unknown field that has a value (and any unknown `limits[].kind`), so a format change shows up in the debug log instead of going unnoticed. Two anonymized responses from November 2026 were added as fixtures
- A "Usage" page, now the first page of the dashboard: for each monitored service it shows the current numbers and reset times, a line chart of the 5-hour usage over the past 7 days (with gaps where the app wasn't running), a bar chart of the peak usage in each of the last 8 long periods (7-day or 30-day, colored green/yellow/red like the widget), and the average of the last 4 finished periods once there are at least 2. Charts are drawn with QPainter, so the exe doesn't grow. A service without a 5-hour window (for example a Codex plan with only a 30-day limit) shows only the bar chart
- Usage history: every successful refresh is now saved to `%APPDATA%\MyUsageMonitor\history.db` (service, period, percentage, time and reset time only; never tokens or conversations) and kept for 90 days. The new "Usage" page is drawn from it. Settings → Advanced → "Clear usage history" deletes it
- Choose which service the tray icon shows: Settings → General → AI services to monitor → "Tray icon shows": Auto (most recently used), Claude or Codex. Auto, the default, switches to whichever service's usage just went up, so the icon follows the AI you're using (and any service added later); right after start, before any change is seen, it shows the highest usage among services with both 5-hour and 7-day limits (a paid plan). If the chosen service is turned off, the icon shows the first enabled one, as before. New `tray_icon` field in `settings.json` (no settings migration needed)
- Bug report and feature request forms for GitHub issues (the bug form asks for the app and Windows versions, how Claude Desktop is installed, and the diagnostics output), `SECURITY.md` for reporting security problems privately, and `CONTRIBUTING.md` with setup steps and the project rules

### Changed

- The new-version notification now repeats about once a day (at most every 23 hours, also across restarts) until you update or skip that version, instead of only once per version. Settings gain `update_check.notified_at`; older settings files simply get one more reminder
- `Transport.get` takes an optional `on_progress` callback (received bytes, total size) that reports download progress for 200 responses; `RequestsTransport` streams the body in 64 KiB chunks when it's given. Every implementation (including the test fake and the diagnostics recorder) was updated
- The tray menu's "New version vX.Y.Z →" item and the new-version notification now open Settings → About (where "Update now" is) instead of the Release page
- Diagnostics now run inside the app, and each release ships a single exe (no more `diagnose-vX.Y.Z.exe`). Settings → Advanced → "Run diagnostics" and clicking a sign-in error notification open a diagnostics window that shows the full report (monospace, scrollable, selectable) with "Copy" and "Run again" buttons; it runs in the background and shows "Running diagnostics…" meanwhile. Before, the separate exe was often missing and the button only showed an unreadable command-prompt error. `python -m usage_monitor.diagnose` (with `--lang`, `--poll`, `--no-api`, `--debug`) still works in a terminal
- The diagnostics tool now speaks English too: its output follows the app language (Settings → General → Language, or the Windows display language). "Run diagnostics" from Settings or a notification uses the app's current language, and `python -m usage_monitor.diagnose --lang en` (or `--lang zh-TW`) picks one in a terminal. Logs stay in Chinese

### Fixed

- With the dashboard open, "Quit" sometimes did nothing, so "Update now" could start the new version while the old one kept running (the new one then saw the old one and closed). Qt cancelled the quit when the dashboard, which only hides when closed, was asked to close before the other windows; the order isn't fixed, so it worked some of the time. The app now quits without asking its windows first
- Scrolling the dashboard with the mouse wheel changed a drop-down (refresh interval, theme, language, tray icon) whenever the pointer passed over it, because Qt's drop-downs react to the wheel on hover. They now ignore the wheel and the page scrolls instead; click a drop-down (or use the keyboard) to change it
- After waking the computer from sleep, the widget could keep showing last night's numbers (for example a red "5h 100% · soon") for several minutes without marking them as old. The app now refreshes as soon as Windows reports it has woken up, and the polling thread checks the clock at least once a minute in case that message never arrives. A period whose reset time has already passed now shows an empty bar and "Reset · updating" until fresh data comes in, instead of the old percentage
- "Start with Windows" silently kept starting the old version after an update: the exe name carries the version number, but the registry entry still pointed to the old file while Settings showed the option as on. At startup the app now rewrites the entry to the running exe when it's on and points elsewhere, so there's no need to turn it off and on again after updating
- The widget now hides when a video goes full screen in a maximized browser window (YouTube, Netflix, Disney+, etc.). Full screen is now decided by the window having no title bar and covering the whole screen, instead of excluding every maximized window; maximized windows with a title bar still don't count
- Opening the dashboard for the first time (and switching the language, which rebuilds it) briefly flashed a series of small windows before the dashboard appeared: each settings card's description label was shown before it was placed in its card, so Qt opened it as a separate top-level window. The label is now shown only after it's in the card; opening the dashboard also got faster (about 1 s → 0.2 s)

## [1.3.0] - 2026-11-02

### Changed

- Service names on the widget are colored per service so two columns are easy to tell apart: Claude orange, Codex white (in the light theme, darker orange and near-black, since white wouldn't show on the light background). Services without an assigned color keep the default gray
- Smaller widget: text 12 → 11 px (service names 11 → 10 px), bar segments 8×14 → 6×11 px, rows 19 → 16 px, with slightly tighter spacing. The two-column widget goes from about 447×69 to 386×59 logical pixels

## [1.2.0] - 2026-11-02

### Changed

- The widget's 10-segment bar now fills continuously: each 1% fills a tenth of a segment (42% → 4 segments + 2/10 of the fifth). Previously each segment stood for 10% and any usage from 1% to 14% lit a whole segment. The percentage is rounded to a whole number first, so the bar always matches the text next to it
- `RowVM.filled` is now a float (0–10)

## [1.1.0] - 2026-11-02

### Changed

- The context menu item that opens the Settings window (in both the widget menu and the tray menu) is now called 「開啟儀表板」 / "Open dashboard" instead of 「設定…」 / "Settings…"
- Settings window font: all text is bold; Traditional Chinese now uses Microsoft JhengHei (微軟正黑體), and English keeps the same font as before
- The Settings section "Services" is now called 「AI 監控對象」 / "AI services to monitor"

### Added

- An 「AI 監控對象」 / "AI services to monitor" submenu in both the widget and tray context menus, with a check item per service (Claude, Codex) to start or stop tracking it without opening the Settings window; it stays in sync with the switches in the Settings window

## [1.0.0] - 2026-11-01

First public release. The app works the same as 0.11.2; this version marks the move to a public repository.

### Changed

- The repository is now public on GitHub, starting from a clean history; earlier development happened in a private repository, and its changes are summarized in the entries below
- From now on, every release uses a v1.x.y (or later) version
- README.md and README.zh-TW.md: added widget screenshots (`docs/images/`), and the first paragraph now says the app supports the Claude Desktop app

## [0.11.2] - 2026-10-31

### Changed (documentation only; app behavior unchanged)

- Project documents are now in English: `README.md` (the Traditional Chinese version moved to `README.zh-TW.md`, and each links to the other at the top), `CHANGELOG.md`, `CLAUDE.md`, `docs/algorithms.md` and the ADRs
- ADR files renamed to English: `0001-adopt-v1-ui.md`, `0002-use-pyside6.md`, `0003-layered-architecture.md`, `0004-i18n.md`, `0005-no-taskbar-embedding.md`
- Code comments, log messages and the `diagnose` output stay in Traditional Chinese for now; the app UI was already bilingual

## [0.11.1] - 2026-10-31

### Changed (documentation cleanup before making the repo public; app behavior unchanged)

- `CLAUDE.md` trimmed: the header keeps a single "matches app version" line instead of per-version change notes; the to-do list became "Feature overview" + "Possible future work"; every item in the old §7 "Open questions" now has a decision written into the relevant section (search all four desktop paths; no WSL / `weekly_scoped` / `spend`; a single tray icon; configurable shortcut; update check on by default), and the section was removed
- `docs/implementation-guide.md` (old pystray/tkinter-era examples) replaced by `docs/algorithms.md`: only token sources, desktop decryption, the Claude/Codex API formats, and error classification and scheduling remain, matching the current code
- Docs, ADRs and comments no longer mention personal names or design files outsiders can't see; wording updated for a public repo (the ubuntu + windows CI split is now justified by "pure-logic tests run faster"; the update-check 404 is described as "no Release yet or the API is temporarily unavailable")

## [0.11.0] - 2026-10-31

### Added

- Taskbar identity: `__main__.py` sets the AppUserModelID `kdwjzh.WindowsClaudeTracker` first thing (`platform/app_identity.py`; failures are only logged), so when run with pythonw the Settings window no longer shows the Python icon on the taskbar or gets grouped with other Python programs
- All windows now use `assets/app.ico` (the new segmented-grid design, 9 sizes from 16 to 256 px); the app falls back to the drawn icon only if the file can't be read. The tray icon is still drawn dynamically from usage
- `THIRD_PARTY_LICENSES.txt`: generated by `scripts/third_party_licenses.py` during `build.ps1`, listing the full licenses of the components bundled in the exe — Python, PySide6/Qt (LGPL-3.0 notice and where to get the source), requests, cryptography, truststore and others — plus the full LGPL-3.0/GPL-3.0 texts (`assets/licenses/`); attached to every Release
- Disclaimer: the README and the Settings "About" page now say "Unofficial tool, not affiliated with Anthropic or OpenAI. Claude, ChatGPT and Codex are trademarks of their respective owners." (Chinese and English)

### Changed

- `build.ps1`: bundles `assets/app.ico` into the app exe with `--add-data` so the packaged build can read it
- Removed `scripts/make_icon.py`: `assets/app.ico` is now provided by the maintainer and is never generated or overwritten by code
- Docs: CLAUDE.md revision 4 (removed the old stage 9 "taskbar embedding", added stage 10 "app icon and taskbar identity", marked completed stages); added ADR 0005 "No taskbar embedding"

## [0.10.0] - 2026-10-31

### Added (stage 8c: update check)

- `core/app_info.py`: the repo owner/name and URLs live only here; `core/semver.py`: version parsing and comparison (`1.10.0 > 1.9.0`, pre-releases don't count as newer, malformed versions never raise)
- `services/update_check.py`: queries `api.github.com/repos/kdwjzh/windows-claude-tracker/releases/latest` (no token); once 30 seconds after start, then every 24 hours; with automatic checks off, only manual checks run; 404/403/429/network errors show "Can't check right now" without a notification; only accepts Release URLs from this repo; notifies once per new version; a version can be skipped
- Tray: when a new version is available, a blue `#7fb3ff` dot at the bottom right of the icon and a "New version vX →" item at the top of the menu; clicking the notification opens the Release page (auth-error notifications still run diagnostics)
- Settings "About" page: version + "Check for updates", status text, "Download", automatic-check switch, "Skip this version", project page, license
- All new text is available in Traditional Chinese and English

### Changed

- Settings `schema_version` 1 → 2: added `update_check` (`enabled` on by default, `skipped_version`, `last_checked_at`, `notified_version`); old settings are migrated automatically
- `TrayVM` gained `update_dot`; `ui/bridge.py` gained the `update_changed` signal; added `platform/launch.open_url()` (https only)
- Adopted the MIT license: added `LICENSE`, `license` in `pyproject.toml`, a "License" section in the README; the Settings "About" page shows `MIT`

## [0.9.0] - 2026-10-30

### Added (stage 8a: local packaging)

- `scripts/build.ps1`: PyInstaller builds `dist\ClaudeUsageTracker.exe` (`--noconsole --onefile`, unused Qt modules excluded, about 50 MB) and `dist\diagnose.exe` (with a console, no Qt, about 14 MB); runs `check.ps1` first by default (`-SkipCheck` skips it)
- `scripts/version_info.py`: the exe file version info (Properties → Details) comes from `__version__`
- `assets/app.ico` and `scripts/make_icon.py`: the app icon reuses the tray icon design, each size (16–256 px) drawn as vectors; the Settings window uses it too
- `README.md`: install, update, uninstall, data sources and privacy, settings fields, troubleshooting, development and release steps

### Added (stage 8b: automated releases)

- `.github/workflows/release.yml`: after a `vX.Y.Z` tag is pushed, on `windows-latest`: verify the tag matches `__version__` (fail if not) → run `check.ps1` → build → generate `SHA256SUMS.txt` → create a GitHub Release with `ClaudeUsageTracker-vX.Y.Z.exe`, `diagnose-vX.Y.Z.exe` and `SHA256SUMS.txt`; notes come from the matching section of this file; tags containing `-` are marked as pre-releases
- `scripts/release_notes.py`: verifies the tag, extracts release notes, detects pre-releases (with tests; the current `__version__` must have a section in this file)

### Fixed

- CI had been failing since stage 0: the ubuntu job passed `-p no:pytestqt` to disable pytest-qt, but the plugin name is `pytest-qt`, so Qt still loaded and crashed on ubuntu without libEGL; changed to `-p no:pytest-qt`
- 6 Qt tests assumed a Chinese UI and failed on English Windows (the GitHub Actions runner): `tests/ui/conftest.py` now makes all Qt tests assume English Windows, and tests that need Chinese set `language: "zh-TW"` themselves; `ui/controller.system_ui_languages()` became its own function so it can be pinned

### Changed

- `ci.yml` runs only on branch pushes and PRs; tags are left to `release.yml` to avoid running twice
- In the packaged build, "Run diagnostics" looks for `diagnose.exe` in the same folder, and otherwise for the newest `diagnose-vX.Y.Z.exe` downloaded from Releases
- `ui/tray/icon.render_pixmap()` gained a `size` parameter so it can draw any size

## [0.8.0] - 2026-10-30

### Added (stage 7: CLI token refresh, off by default)

- `platform/cli_refresh.py`: `ClaudeCliRefresher` finds `claude.cmd`/`claude` (`.cmd` runs through `cmd.exe /d /c`), checks `--version` ≥ 2.0.63, then runs `claude -p . --no-session-persistence` so the CLI refreshes with its own refresh token; this app never touches the refresh token
  - `CREATE_NO_WINDOW` and timeouts (15 seconds for the version check, 90 seconds for the refresh); the working directory is a temp folder
  - At least 30 minutes between attempts; the version check result is remembered, and a too-old CLI is not tried again
- `ClaudeProvider.configure_cli_refresh()`: refreshes only when **no usable token exists and the CLI token has merely expired**, then re-reads the file; never runs while a desktop token is usable (to avoid wasting quota)
- The `allow_cli_refresh` setting can be toggled at any time and applies immediately; the Settings hint text was updated

## [0.7.1] - 2026-10-30

### Fixed

- The widget's context menu got covered by the widget a few seconds after opening: re-asserting TOPMOST every 2 seconds raised the widget above the menu. Re-asserting is now skipped while any context menu (widget or tray) is open, and resumes once it closes

## [0.7.0] - 2026-10-30

### Added (stage 6.5: internationalization)

- Traditional Chinese and English (CLAUDE.md §3.8, ADR 0004); internationalization moved from non-goals into scope
- `language` setting: `"system"` (default, follow the Windows display language), `"zh-TW"`, `"en"`; a "Language" drop-down under Settings "General → Widget". Switching immediately changes the widget, hover card, tray tooltip and menu, notifications and the Settings window (the Settings window is rebuilt and stays on the same page)
- `core/i18n.py`: `Lang`, `resolve_language()`, translation tables for both languages and `t()`; tests ensure the keys and `{parameters}` match and that the English table contains no Chinese
- `core/timefmt.py` formats by language: English "2h 13m", "4d 3h", "29d", "soon", "today 20:20", "12 min ago"

### Changed (shared interfaces)

- `core/errors.py`: added `ErrReason`, and `PollError` gained `reason`; every place that raises `PollError` passes a reason, the UI translates by reason, and `message` is for logs only
- `source_label` / `Token.source` / `CredentialSource.name` became codes: `desktop`, `cli`, `codex_cli` (previously Chinese display names), translated by the UI; `diagnose` still shows Chinese
- viewmodel functions gained a `lang` parameter (defaulting to Traditional Chinese, so existing Chinese output is unchanged)

### Fixed

- Less than a minute before a reset, the hover card said "即將重置後" / "(in soon)"; it now says "即將重置" / "Resets soon"

## [0.6.0] - 2026-10-29

### Added (stage 6: Settings window)

- `ui/settings_dialog/`: a Windows 11-style Settings window (design artboard 5) with "General / Advanced / About" navigation on the left; dark/light follows the widget theme
  - General: refresh interval, start with Windows, show widget, lock position, opacity slider, auto-hide in full screen, show/hide shortcut (press "Change", then the new combination; a failed registration is reported), theme, per-service switches and connection status
  - Advanced: allow CLI token refresh (only stored for now; the feature arrives in stage 7), open log folder, run diagnostics
  - About: version, settings file and log file locations
- Every option is written to `settings.json` and applied immediately, with no "Save" button; changes made from the context menu or shortcut sync back to the Settings window
- Service switches apply immediately: `Scheduler.set_providers()` doesn't wait for an in-flight poll and applies at the start of the next cycle; newly enabled services poll right away, existing ones keep their schedule
- "Settings…" in the context menu and tray menu now works
- `ui/viewmodel.service_status()`: service status text for the Settings window ("Connected · Source: Desktop app", "Not signed in · …", and so on)

## [0.5.3] - 2026-10-29

### Changed

- Narrower widget again (no big gap to the right of the text, close but not touching): each column's width now follows its **current** text, leaving only 4 px (`text_slack`) after the longest row; if the title (including notes such as "· Not signed in") is wider, the title wins. The two-column widget went from 489 to about 440 logical pixels
- The period label area is at least 24 px; wider labels such as "30d" grow to their actual width + 5 px so they don't touch the bar
- Bar-to-text gap 8 → 6, handle-to-content gap 12 → 10, right padding 10 → 8
- When the width changes with the text, a widget on the right half of the screen keeps its right edge fixed and grows to the left (`placement.keep_anchor`), so it never creeps off screen
- Removed 0.5.2's `TEXT_WIDTH_SAMPLES` (text is now measured as rendered)

## [0.5.2] - 2026-10-29

### Changed

- Narrower widget (it was too wide): the row text area was a fixed 112 px and is now measured with the actual font from `theme.TEXT_WIDTH_SAMPLES` (the longest possible text) + 4 px; column gap 14 → 12 px, right padding 14 → 10 px. On Windows the two-column widget went from 541 to 489 logical pixels
- Column widths stay fixed and don't jump with the numbers; a new test ensures the longest text the viewmodel can produce always fits

## [0.5.1] - 2026-10-29

### Changed

- Periods a service doesn't report (for example, Codex with only a 30-day quota and no 5h window): previously shown as "—", now drawn as an empty bar with `0%`; the hover card says the plan doesn't report this period, and the tray tooltip shows `5h 0%`
- "Loading" and "error" rows still show "—"; the data model still uses `Window.available` to tell "no data" from "0%" — only the display changed

## [0.5.0] - 2026-10-29

### Added (stage 5: Codex)

- `providers/codex/`: `auth.json` credentials (expiry read from the access token's JWT; no API call once expired), the `wham/usage` call, parsing, `CodexProvider`
- Windows are classified by `limit_window_seconds` and labeled accordingly (`5h` / `7d` / `30d`) regardless of primary/secondary order; `reset_after_seconds` is used when `reset_at` is missing
- Registered in `providers/registry.py`; apart from those two lines, nothing in `providers/claude/`, `services/` or `ui/` changed
- Enable it by adding `"codex"` to `providers` in the settings file

### Notes

- Measured: the tested Codex account has a single window, `limit_window_seconds = 2592000` (30 days), with no 5-hour window (see 0.5.1 for how it's displayed)

## [0.4.0] - 2026-10-29

### Added (stage 4: tray + floating widget, design v1)

- `ui/theme.py`: all v1 colors (dark/light) and sizes
- `ui/viewmodel.py`: ProviderState → VMs for the widget, hover card and tray (pure functions), with golden tests for the eight states in artboard 2; auth errors notify only once
- `ui/widget/`: painter (10-segment bar, error `!`, dimmed when stale, lock icon, blue drag outline), placement (default position, snapping within 12 px, per-screen saved position, back to the primary screen if the screen is gone or the position is off screen), menu, widget (dragging, double-click refresh, context menu, 0.5-second hover)
- `ui/hovercard.py`, `ui/tray/` (64×64 icon, red/gray dots, 127-character tooltip, left-click toggle)
- `ui/bridge.py`: state updates from the background thread return to the main thread through Qt signals
- `ui/controller.py`: show/hide (manual and full-screen tracked separately), re-assert TOPMOST and check full screen every 2 seconds, redraw countdowns every 60 seconds, Ctrl+Alt+U, theme follows Windows, re-place when screens change
- `platform/`: single_instance, autostart, hotkey, fullscreen, topmost, launch (open log, run diagnostics)
- `bootstrap.py`: `python -m usage_monitor` starts the whole app; unhandled exceptions go to the log

### Notes

- "Settings…" is disabled until stage 6
- Qt tray notifications don't support custom buttons, so clicking the notification runs diagnostics instead
- Running diagnostics opens a visible console window (a deliberate exception to `CREATE_NO_WINDOW`)

## [0.3.0] - 2026-10-29

### Added (stage 3: services)

- `services/logging_setup.py`: RotatingFileHandler (1 MB × 2); a masking filter on the handler masks `sk-ant-…`, `Bearer …` and JWTs in messages, arguments and tracebacks
- `services/settings/`: `Settings` (with `schema_version`), lenient per-field validation (a bad field falls back to its default and is logged), version migration (v0 → v1), atomic writes, change notifications; a malformed file is saved as `settings.json.broken` instead of being overwritten; files from a newer version are read but never written
- `services/state_store.py`, `services/subscribers.py`: hold each service's `ProviderState` and notify subscribers; one failing subscriber doesn't affect the others
- `services/scheduler.py`: independent scheduling and backoff per service (`30s × 2^(n-1)`, capped at the interval, the larger of that and `Retry-After`); pauses on auth errors and compares the credential signature every 60 seconds; keeps old data marked `stale` on failure; schedules an early poll at `resets_at + 10 seconds`; any exception affects only that service

### Notes

- Settings gained `widget.theme` (`system` / `dark` / `light`) for the "Theme" option in design artboard 5

## [0.2.0] - 2026-10-29

### Added (stage 2: diagnostics)

- `python -m usage_monitor.diagnose`: walks through the CLI credentials, each desktop candidate folder (files, token cache, DPAPI, each entry's scopes / masked token / expiry, with `→` marking the token that will be used), the moved-data markers in old paths and the actual API result, then lists where it got stuck and how to fix it
- `--no-api`: check token sources only; `--poll claude`: call the API only
- Output contains only masked tokens (first 14 + last 4 characters; short ones are fully masked), and token cache keys show only the scopes, never the install or account IDs

## [0.1.0] - 2026-10-29

### Added (stage 1: Claude core)

- `core/levels.py` (70/90 thresholds), `core/timefmt.py` (countdowns, reset times, "ago"), `core/windows.py` (window seconds → `5h` / `7d` / `30d`)
- `core/json_access.py`: lenient reads of JSON from undocumented APIs
- `platform/paths.py`, `platform/oscrypt.py` (DPAPI + AES-GCM), `platform/http.py` (`RequestsTransport`: requests carrying a token may only go to `api.anthropic.com` / `chatgpt.com`, and redirects are not followed), `platform/clock.py` (`SystemClock`)
- `providers/claude/`: CLI and desktop token sources (including the new `Claude-Data` path), the usage API, the Messages header fallback, `ClaudeProvider`
- `providers/registry.py`
- `python -m usage_monitor.diagnose --poll claude`: queries once and prints the usage (full diagnostics arrive in stage 2)

### Changed

- ruff pinned to 0.17.3, the same version in `pyproject.toml` and pre-commit, so both give the same results

## [0.0.1] - 2026-10-29

### Added (stage 0: tooling and skeleton)

- `pyproject.toml`: `src/` layout, dependencies, ruff, pyright (strict for core/providers/services), pytest, coverage, import-linter rules
- Package skeleton per CLAUDE.md §4.1: `core`, `providers`, `platform`, `services`, `ui`
- `core/models.py`: `Window`, `Usage`, `ProviderState` (all frozen)
- `core/errors.py`: `ErrKind`, `PollError`
- `core/interfaces.py`: the `Provider`, `CredentialSource`, `Transport` and `Clock` protocols, plus `Token` and `Response`
- `tests/fakes.py`: `FakeClock`, `FakeTransport`, `FakeProvider`, `FakeCredentialSource`
- `scripts/check.ps1`, GitHub Actions CI (ubuntu runs pure logic, windows runs Windows/Qt tests)
- `pre-commit`: ruff, gitleaks
- ADRs 0001–0003

[Unreleased]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.7.0-beta.1...HEAD
[2.7.0-beta.1]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.6.0...v2.7.0-beta.1
[2.6.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.4.0...v2.5.0
[2.4.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.3.1...v2.4.0
[2.3.1]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.3.0...v2.3.1
[2.3.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v1.3.0...v2.0.0
[1.3.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/kdwjzh/windows-claude-tracker/compare/v0.11.2...v1.0.0
[0.11.2]: https://github.com/kdwjzh/windows-claude-tracker/releases/tag/v0.11.2
