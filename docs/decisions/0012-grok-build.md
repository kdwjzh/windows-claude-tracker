# 0012 Track Grok Build (formerly Cursor) through its own usage RPC

- Status: accepted
- Date: 2026-12-18

## Context

CLAUDE.md §1 listed Cursor and Grok as non-goals. Cursor was renamed Grok Build at the end of 2026-11 and is sold as part of xAI's plans; the maintainer uses it and wants it on the widget. Its "Plan & Usage" panel shows one bar: "Included Usage 50%, resets 2027-01-04".

What was found (tested on the maintainer's machine on 2026-12-18, Grok Build 3.35.4, legacy Free plan):

- The app still keeps its data in `%APPDATA%\Cursor\`. The access token is the `cursorAuth/accessToken` row of the SQLite file `User\globalStorage\state.vscdb`, stored as `cursor-safe-storage:v1:` + base64 of Chromium OSCrypt `v10` data. The AES key is `os_crypt.encrypted_key` in `%APPDATA%\Cursor\Local State`, the same scheme as Claude Desktop (§3.2). Builds without encryption at rest store the plain JWT. The JWT is valid for about two months; Grok Build renews it itself
- `POST https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage` with `Authorization: Bearer <token>`, body `{}`, answered HTTP 200 with `billingCycleStart` / `billingCycleEnd` (epoch milliseconds as strings), `planUsage.totalPercentUsed` (50, the panel's number), `autoPercentUsed` (100) and `apiPercentUsed` (0). The cycle was 2026-12-04 18:10 UTC to 2027-01-04 18:10 UTC (31 days)
- `POST …/DashboardService/GetSandUsageStatus` (same auth) answered HTTP 200 with `cursorPlanName: "Free"`, `grokPlanLabel`, `includedLimitZero: true` and no `usagePercent`. Its field list (from the app's own code) has `usagePercent`, `currentPeriodStart` and `nextResetTimestampUtc`: this is the pool of the new unified plans, empty on a legacy plan
- `GET https://cursor.com/api/usage-summary` with the cookie `WorkosCursorSessionToken=<user id>%3A%3A<token>` returns similar numbers; community write-ups say it changed its cookie format in 2026-11 and can report the previous period
- Unified plans can also be read through the Grok CLI (`~/.grok/auth.json`, `cli-chat-proxy.grok.com/v1/billing`). The CLI isn't installed here, so it can't be tested

## Decision

- Add a `grok_build` provider that reads the token as above (decrypting with `platform/oscrypt.py`, accepting a plain JWT too) and calls `GetCurrentPeriodUsage`
- The widget's long row is `totalPercentUsed`, resetting at `billingCycleEnd`, so it matches Grok Build's own panel. There is no short window: the 5h row stays empty, like a Codex account with only a 30-day window. `autoPercentUsed` and `apiPercentUsed` go into `Usage.scoped`, labeled "Auto" and "API", so the hover card shows a full Auto pool behind a 50% total
- The plan badge comes from `GetSandUsageStatus` `cursorPlanName`, looked up like the Claude plan (at start, when the token changes, every 24 hours; a failure only leaves the badge empty). When that response reports a non-zero included pool (`includedLimitZero` not true and `usagePercent` present), the account is on a unified plan: `GetSandUsageStatus` is then called on every poll and its `usagePercent` / `nextResetTimestampUtc` become the long row. This branch is untested
- The token is sent only to `api2.cursor.sh` (`platform/http.py`). The refresh token is never read
- The billing cycle is monthly and 28–31 days long, so any cycle of 28 days or more is labeled `30d` (the same label as Codex's monthly window), instead of a label that changes every month (maintainer's choice)
- The reset time is shown in local time like every other service, even when that falls on the day after the date in Grok Build's panel (18:10 UTC is 02:10 the next day in Taiwan) (maintainer's choice)
- Display name "Grok Build". Title color purple `#b48cff` (light theme `#7a4fd6`) (maintainer's choice): Grok's brand colors are black and white like OpenAI's, white is already Codex's, and Grok's orange `#FF6308` is too close to Claude's

## Reasons

- `GetCurrentPeriodUsage` is the call Grok Build itself uses for this panel, needs only the bearer token, and gave the exact number on screen
- Reading the token needs nothing new: the same OSCrypt code as Claude Desktop, and stdlib `sqlite3`
- `totalPercentUsed` as the headline matches what the user sees in Grok Build; Auto and API as separate rows would show 100% and 0% next to a panel that says 50%

## Alternatives

- `cursor.com/api/usage-summary` as the main call or as a fallback: adds a second host and a cookie format that already changed once, and may report the previous period. Not used for now; can be added as a fallback if the RPC starts rejecting accounts
- Auto and API as the widget's two rows: doesn't match Grok Build's own number
- The Grok CLI billing API for unified plans: needs the Grok CLI installed and signed in, and renewing its token means running the CLI in the background. Left for when a unified-plan account can be tested
- Labeling the row with the real cycle length (`31d`, `28d`): accurate but changes every month for the same plan
