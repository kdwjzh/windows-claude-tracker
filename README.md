# Claude Usage Tracker

**English** | [繁體中文](README.zh-TW.md)

A small always-on-top widget that sits just above the Windows taskbar and shows your **Claude** (Pro/Max subscription), **Codex** (ChatGPT account), **Antigravity** and **Grok Build** (formerly Cursor) usage percentages and reset countdowns. It supports the Claude Desktop app.

> This is an unofficial tool, not affiliated with Anthropic, OpenAI, Google or xAI. Claude, ChatGPT, Codex, Antigravity, Grok Build and Cursor are trademarks of their respective owners.

```
┃ Claude [PRO]                    │ Codex [PLUS]
┃ 5h  ■■■■□□□□□□  42% · 2h 13m    │ 5h  ■□□□□□□□□□  12% · 3h 40m
┃ 7d  ■□□□□□□□□□  18% · 4d 3h     │ 7d  ■■□□□□□□□□  26% · 5d 2h
```

<img src="docs/images/widget-en.png" alt="Claude Usage Tracker widget" width="550">

- Your plan (Pro, Max 5x, Plus, Free…) next to each service name
- Claude shows usage only for paid plans (Pro/Max): with a Free account the Claude column shows "Unsupported"
- Antigravity (off by default; turn it on under "AI services to monitor"): shown while Antigravity is running. The free / Google AI Plus quota has only weekly limits, and since 2026-11-30 only the Gemini group, so its rows are 5h (empty) and 7d. When the weekly-only quota reports exactly two model groups, the two rows are those groups instead: `Gem` (Gemini) and `C/G` (Claude and GPT)
- Grok Build (off by default; turn it on under "AI services to monitor"): the same "Included Usage" percentage as Grok Build's own "Plan & Usage" panel, in a `30d` row (the billing cycle is monthly) with an empty 5h row; the hover card also shows the Auto and API parts. The reset time is in your local time, so it can be a day later than the date Grok Build shows
- Green below 70%, yellow 70–89%, red 90% and above; hover over the widget to see the exact reset time and per-model weekly limits such as Fable, and for Claude what the weekly limit was used for (Code, Chat, Duet…)
- Dashboard "Usage" page: whether this period's quota will last (pace and a run-out estimate), when you used it and hit the 5-hour limit over the last 8 days, and how this period compares with earlier ones, counting early resets. Hover over a line chart to see the values at that moment. Drag a card's handle (or use its ⋯ menu) to change the order; the widget columns follow the same order
- Tray icon (check it when the widget is hidden), auto-hide in full screen, `Ctrl+Alt+U` to show/hide
- Optional ring layout (right-click the widget → "Widget layout", or Settings → Appearance): one ring per service, with its logo in the middle, in a smaller widget. Drag it past the left or right edge of the screen and hold it there for a moment to stand it upright (past the top or bottom edge to lay it down again), or pick "Ring direction" in the same places. The outer ring and the percentage are the 5-hour usage (the long window for services without one), the thin arc inside is the 7-day usage; hover a ring for the reset times
- Optional glass style (Settings → Appearance → "Interface style"): the widget and its hover card blur and bend what is behind them and turn bright on a bright background, the hover card grows out of the widget like a drop of liquid, and the dashboard gets a blurred see-through background drawn by Windows, with glass cards and buttons. For the widget, the hover card and the dashboard's drop-down lists and menus, the app reads the part of the screen behind them while they are shown; it stays in memory and is never saved or sent
- Supports the **Microsoft Store version of Claude Desktop** (data in `%LOCALAPPDATA%\Claude-Data\`)
- English and Traditional Chinese; follows your Windows display language by default and can be switched in Settings

## Install

1. Download the latest release from [Releases](https://github.com/kdwjzh/windows-claude-tracker/releases):
   - `ClaudeUsageTracker-vX.Y.Z.exe` (the app)
   - Check the file against `SHA256SUMS.txt` if you like: `Get-FileHash .\ClaudeUsageTracker-vX.Y.Z.exe`
2. Put the exe in a permanent folder (for example `%LOCALAPPDATA%\Programs\ClaudeUsageTracker\`) and double-click it
3. The widget appears above the right end of the taskbar and an icon appears in the tray. Right-click → "Open dashboard" to turn on "Start with Windows"

Requirements: Windows 10/11 (64-bit). **Run it as a normal user**, not as administrator: Claude Desktop encrypts its token with Windows DPAPI, which only the signed-in user can decrypt.

On first run, Windows SmartScreen may say "Windows protected your PC" (the exe is not code-signed): click "More info" → "Run anyway".

### Updating

When a new version is out, a blue dot appears at the bottom right of the tray icon, the tray menu gets a "New version vX.Y.Z →" item at the top, and you get a notification, repeated about once a day until you update or press "Skip this version". Clicking either opens Settings → About.

Press "Update now" there: the app downloads the new exe from GitHub Releases into the same folder as the current one, checks its SHA-256 against the release's `SHA256SUMS.txt`, starts it and quits; the new version then deletes the old exe. Nothing is downloaded until you press the button. Your settings and usage history carry over, and "Start with Windows" switches to the new exe automatically.

If the update fails (for example the folder isn't writable), the old version keeps running: press "Download" to open the Release page, quit the old version (tray right-click → "Quit"), download the new exe and run it. Versions up to v1.3.0 don't have "Update now", so updating from them is always done this way.

### Uninstall

1. Settings → turn off "Start with Windows", then quit the app
2. Delete the exe
3. Delete settings and logs: `%APPDATA%\MyUsageMonitor\`

## Where the data comes from

| Service | Token source | Usage API |
| --- | --- | --- |
| Claude | ① Claude Code CLI: `%USERPROFILE%\.claude\.credentials.json` (only if not expired)<br>② Claude Desktop: `%LOCALAPPDATA%\Claude-Data\claude_*`, `%APPDATA%\Claude\`, the old Store path | `api.anthropic.com/api/oauth/usage` |
| Codex | `%USERPROFILE%\.codex\auth.json` (or `%CODEX_HOME%`) | `chatgpt.com/backend-api/wham/usage` |
| Antigravity | `%USERPROFILE%\.gemini\antigravity\daemon\hub_*.json` (written by the running Antigravity; no Google sign-in is used) | Antigravity's own language server on `127.0.0.1` |
| Grok Build | `%APPDATA%\Cursor\User\globalStorage\state.vscdb` (the sign-in Grok Build keeps, decrypted like Claude Desktop's) | `api2.cursor.sh` (`GetCurrentPeriodUsage`, the call Grok Build itself uses) |

Privacy and security:

- These files are only **read**, never modified, and the refresh token is never used (so the official apps never get signed out)
- Tokens are sent only to `api.anthropic.com`, `chatgpt.com` and `api2.cursor.sh` (Antigravity's local token only to `127.0.0.1` on your computer), and never written to logs, settings or anywhere else
- Usage history (`%APPDATA%\MyUsageMonitor\history.db`) keeps only the percentages and times from each refresh, for 90 days, on your computer; Settings → Advanced → "Clear usage history" deletes it
- Usage is checked every 5 minutes by default. These usage APIs are undocumented, so a format change may temporarily stop the numbers from showing

## Settings file

Location: `%APPDATA%\MyUsageMonitor\settings.json`. Prefer the Settings window (changes apply immediately); edit the file by hand only with the app closed. If the file is broken, the app starts with defaults and saves the original as `settings.json.broken`.

| Field | Default | Description |
| --- | --- | --- |
| `interval_minutes` | `5` | Refresh interval in minutes, 1–1440 |
| `providers` | `["claude"]` | Services to show, in the order of the widget columns and the dashboard's Usage page cards: `"claude"`, `"codex"`, `"antigravity"`, `"grok_build"`. A service you turn on is added at the end; drag the cards on the Usage page to reorder |
| `allow_cli_refresh` | `false` | When the Claude Code CLI token has expired and no other sign-in works, run `claude -p . --no-session-persistence` so the CLI refreshes itself (uses a little quota, at most once every 30 minutes, needs Claude Code ≥ 2.0.63) |
| `language` | `"system"` | `"system"` (follow Windows), `"zh-TW"`, `"en"` |
| `tray_icon` | `"auto"` | Which service the tray icon draws: `"auto"` (the one whose usage went up most recently; right after start, the highest usage among those with both 5h and 7d limits), `"claude"`, `"codex"`, `"antigravity"` or `"grok_build"`; a service that's turned off falls back to the first enabled one |
| `widget.visible` | `true` | Show the widget |
| `widget.locked` | `false` | Lock the position (no dragging) |
| `widget.opacity` | `0.9` | Background opacity, 0.3–1.0 |
| `widget.screen` / `widget.pos` | `null` | Screen and relative position of the widget; `null` means the default (bottom right of the work area) |
| `widget.hide_on_fullscreen` | `true` | Hide automatically while a video or game is full screen |
| `widget.hotkey` | `"Ctrl+Alt+U"` | Show/hide shortcut (modifiers + A–Z / 0–9 / F1–F24) |
| `widget.theme` | `"system"` | `"system"` (follow Windows), `"dark"`, `"light"` |
| `widget.layout` | `"bars"` | Widget layout: `"bars"` or `"rings"` |
| `widget.upright` | `false` | Whether the rings stand upright |
| `widget.glass` | `false` | Interface style: `false` = Normal, `true` = Glass (dark, or bright on a bright background, whatever the theme; `widget.opacity` isn't used) |
| `update_check.enabled` | `true` | Check GitHub for the latest version 30 seconds after start and every 24 hours (connects only to `api.github.com` and sends no personal data); when off, it checks only when you press "Check for updates" in About or choose it from the right-click menu |
| `update_check.skipped_version` | `null` | Version saved by "Skip this version"; you won't be reminded about it again |
| `update_check.last_checked_at` / `notified_version` / `notified_at` | `null` | Maintained by the app: time of the last successful check, and the version and time of the last new-version notification |

## Troubleshooting

Run diagnostics first: Settings → Advanced → "Run diagnostics" (also offered when a sign-in error notification appears). A window goes through each Claude token source, the decryption and the API response step by step, and the final summary says where it got stuck. It checks Claude only: for Codex, Antigravity or Grok Build, use the log instead (right-click → "Open log"). **The output never contains full tokens: press "Copy" and paste it into a [bug report](https://github.com/kdwjzh/windows-claude-tracker/issues/new/choose).** The output is in the app's language. Security problems: please report privately, see [SECURITY.md](SECURITY.md).

| Symptom | Likely cause and fix |
| --- | --- |
| "Not signed in" next to the service name | No token found: open Claude Desktop (or the `claude` CLI) and sign in; for Codex, sign in with the Codex CLI; it recovers within a minute |
| "Rejected" next to the service name | The server refused the sign-in (HTTP 401/403): sign in again in Claude Desktop (or the `claude` CLI); for Codex, sign in again with the Codex CLI; for Grok Build, open it and check you're signed in. If Claude stays rejected, run diagnostics |
| "Unsupported" next to Claude, with a "FREE" badge | Claude shows usage only for paid plans (Pro/Max/Team/Enterprise); the app checks again once a day and starts tracking by itself after you upgrade |
| "Expired" | Open Claude Desktop so it refreshes the sign-in; if you only use the CLI, turn on "Allow CLI token refresh"; for Codex, sign in again with the Codex CLI |
| Diagnostics says "DPAPI couldn't decrypt the key" | The app isn't running as the user signed in to Windows (for example, run as administrator); start it with a normal double-click |
| Numbers are dimmed and "12 min ago" appears next to the service name | The network or server is temporarily unavailable; you're seeing the last numbers and they update once it recovers. On a corporate network, make sure `api.anthropic.com` is reachable |
| "Not running" next to Antigravity | Antigravity isn't open; the numbers appear within a minute after you open it |
| "Not signed in" or "Expired" next to Grok Build | Open Grok Build and check you're signed in; it renews the sign-in itself and the numbers come back within a minute |
| Codex 5h shows 0% | Your plan only has a long window (for example 30 days), with no 5-hour window |
| The shortcut does nothing and Settings shows red text | Another app has taken it; pick a different one in Settings |
| The Glass style only blurs, or doesn't show | This PC can't draw the bent glass (it needs OpenGL 3.3), so the widget uses a plain blur, or its normal background on Windows 10 or when Windows' transparency effects are off; the log has the reason |
| The widget is gone | Left-click the tray icon or press `Ctrl+Alt+U`; if it ended up off screen, tray right-click → "Reset position" |

Log: `%APPDATA%\MyUsageMonitor\monitor.log` (right-click → "Open log"). All tokens are masked in the log.

## Development

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\pre-commit.exe install
.\.venv\Scripts\pythonw.exe -m usage_monitor          # run
powershell -ExecutionPolicy Bypass -File scripts\check.ps1   # must pass before finishing any change
powershell -ExecutionPolicy Bypass -File scripts\build.ps1   # build into dist\
```

Architecture, rules and specs are in [CLAUDE.md](CLAUDE.md), key decisions in [docs/decisions/](docs/decisions/), and the change log in [CHANGELOG.md](CHANGELOG.md). Pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Code comments and log messages are in Traditional Chinese.

### Releasing a new version

1. Update `__version__` in `src/usage_monitor/__init__.py` (SemVer, for example `1.2.0`)
2. Add a section for that version to `CHANGELOG.md`
3. Commit and push
4. Tag and push the tag:

   ```powershell
   git tag v1.2.0
   git push --tags
   ```

GitHub Actions runs all checks, builds, and creates the Release (with `ClaudeUsageTracker-vX.Y.Z.exe`, `THIRD_PARTY_LICENSES.txt` and `SHA256SUMS.txt`; the notes come from CHANGELOG). Tags containing `-` (for example `v1.2.0-beta.1`) are marked as pre-releases.

To try a local build first: `scripts\build.ps1` produces `dist\ClaudeUsageTracker.exe` and `dist\THIRD_PARTY_LICENSES.txt`. The app icon `assets\app.ico` is a designed file, not generated by code; to change the icon, replace that file (it must contain all 9 sizes from 16 to 256 px).

## License

Released under the [MIT](LICENSE) license. The licenses of the third-party components bundled in the exe (PySide6/Qt under LGPL-3.0, plus requests, cryptography, truststore, the Lobe Icons logo files and others) are listed in `THIRD_PARTY_LICENSES.txt` attached to every Release.

This is an unofficial tool, not affiliated with Anthropic, OpenAI, Google or xAI. Claude, ChatGPT, Codex, Antigravity, Grok Build and Cursor are trademarks of their respective owners.
