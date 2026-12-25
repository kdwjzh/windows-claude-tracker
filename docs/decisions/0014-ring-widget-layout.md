# 0014. Optional ring layout for the widget

- Date: 2026-12-25
- Status: accepted (horizontal version; a vertical one may follow)

## Context

The maintainer wants a smaller, more visual widget that users can choose instead of the bars. ADR 0001 rejected double rings as *the* design because they leave no room for the reset times. This adds them as a choice; the bars stay the default.

## Decision

- `widget.layout` in `settings.json`: `"bars"` (default) or `"rings"`, chosen under Settings → Appearance → "Widget layout". It is separate from the interface style (Normal / Glass) and the theme, and every combination works. It isn't called "theme" because that name already means dark / light
- One ring per service in a pill-shaped panel, in the shared service order (ADR 0011). The outer ring and the percentage below are the 5-hour window; the thin arc inside is the long window. A service without a 5-hour window shows its long window on the outer ring and has no inner arc
- The rings lie in a row or stand in a column. Dragged past the left or right edge of the screen and held there for 1.2 seconds they become a column, past the top or bottom edge a row, while still being dragged; anywhere else a drag only moves the widget. The direction can also be picked in the context menu and under Settings → Appearance, for users who turned it by accident
- The outer ring has the service's title color, then yellow from 70% and red from 90% (the same thresholds as the bars). The inner arc is white (dark in the light theme) with the same yellow and red. With the glass style both arcs glow in more vivid colors (added 2026-12-26)
- The service's logo in the middle, see "Logos" below
- The outer ring and the inner arc turn twice together (2.4 seconds, 0.3 more for each ring further right, and the inner arc in four fifths of its ring's time; at first only the inner arc) when new data arrives, all rings starting at the first service's data, redrawn at the screen's refresh rate: Qt's own animations run at about 60 frames a second, which looked jerky on a 120 Hz screen. It doesn't spin all the time: that would distract and keep redrawing the widget
- Reset times and error reasons are in the hover card only

## Reasons and alternatives

| Alternative | Why not |
| --- | --- |
| Replace the bars | The bars show the reset times at a glance |
| Average or highest window on the outer ring | Unclear which limit the number means |
| Put the choice into the interface style list | Every new layout would double the list |

## Size

The panel is 40 px tall and 121 px wide with two services (the bars are 59 px tall). The maintainer picked this size by dragging a preview; the first versions were 69 and 54 px tall. At this height the text is 4 px from the edge, so the glass edge gets thinner on short windows (`GlassMetrics.bezel_part`) and the hover glow is 3 px instead of 6. The bars and the hover card look the same as before.

## Logos

The first version had a letter in the middle (C, X for Codex, A, G). The maintainer replaced the letters with the official logos the same day, after the brand rules were checked:

- Anthropic and OpenAI allow their logos only with permission and forbid changes; Google wants a request for product icons; Cursor's page doesn't say, and xAI's couldn't be read
- The files come from Lobe Icons (MIT). That license covers the image files, not the trademarks
- Many similar tools show these logos to tell services apart, so the maintainer accepted the remaining risk: a company may ask for its logo to be removed

So the logos are never recolored, dimmed, turned or redrawn, appear only inside the rings, and the "unofficial tool" notice stays. Deleting a file from `assets/logos/` brings the letter back. Self-drawn icons were the alternative without that risk; the maintainer preferred the logos because they are recognized at once. Codex shows the OpenAI logo, which more people know than Codex's own.

## Costs

- No reset time, plan badge or period label without hovering
- When the glass can't be drawn and Windows blurs the background instead, the panel has small rounded corners, because Windows can't blur a pill shape
