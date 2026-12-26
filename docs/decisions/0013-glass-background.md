# 0013. Optional glass style

- Date: 2026-12-25
- Status: accepted, off by default (labeled experimental until the maintainer removed the label the same day)

## Context

The maintainer wants the widget to look like a piece of glass: blurred, with the background bending at the edges, while the text stays readable on any wallpaper.

## Decision

- `widget.glass` in `settings.json`, default `false`, chosen under Settings → Appearance → "Interface style" (Normal / Glass). The theme stays a separate setting because it also decides the look of Normal and of the diagnostics window. With Glass, the opacity and theme settings have no effect on the widget and the dashboard and are hidden in Settings. The rest of the widget (layout, bars, interactions) doesn't change; only the background image and the text colors (`theme.GLASS`) do
- `platform/backdrop.py` captures what is behind the widget with the Windows Magnification API, leaving out the widget itself. `ui/widget/glass.py` draws the glass from it with an OpenGL shader, off screen
- Both run on one background thread: a capture waits for the next screen refresh (about 10 ms), which would block the UI. The finished image goes to the main thread through a Qt signal
- The hover card uses the same glass. It appears once its glass image is ready (about 0.1 s) instead of flashing a plain background first, and grows out of the widget like a drop of liquid (added later on 2026-12-25)
- The dashboard uses Windows' public acrylic, which works on a window with a title bar, not the refraction: a normal window can be partly covered, and the capture would show the covering window in the glass. Windows turns it solid gray while the window is inactive. Without acrylic (before Windows 11 22H2, transparency effects off) the dashboard keeps its normal look. Its cards, buttons and side bar are painted as glass with bright edges (`ui/settings_dialog/glass_panes.py`), not refracted: the acrylic behind them is already too blurred to bend (added later on 2026-12-25). Its drop-down lists and menus open in windows of their own, so they use the same refracting glass as the hover card (`PopupGlass`, added 2026-12-26)
- One thread for the widget, the hover card and the dashboard's lists and menus, for as long as the glass is on, because the Magnification API stops working once two threads overlap. Each window has its own capture, and they are only closed together: closing one makes the others fail. A window is captured only while it is visible: about 60 times a second while something changes, 10 times a second otherwise, and an unchanged background isn't drawn again
- Any failure (no OpenGL 3.3, capture not possible) is logged and the widget falls back to a plain blur drawn by Windows (`platform/blur.py`), then to its normal background when that isn't possible either (Windows 10, transparency effects off). The glass is tried again each time the widget is shown
- The glass is dark in both themes. The shader limits how bright it can get, so the text needs only a faint shadow. On a mostly bright background the widget and the hover card switch to bright glass with dark text instead (added 2026-12-26): there the limit turned the dark glass into a gray or black block, and white text rules out anything lighter. For both, `tests/windows_only/test_glass_contrast.py` checks a contrast of at least 4.5 on several backgrounds
- Captured pixels stay in memory: never written to disk, logged or sent anywhere

## Reasons and alternatives

| Alternative | Why not |
| --- | --- |
| Windows Acrylic (public API) | Turns solid gray on frameless windows. Used for the dashboard, which has a title bar |
| Accent blur (undocumented API) | Works, but only blurs: no bending at the edges. Used as the fallback |
| `WDA_EXCLUDEFROMCAPTURE` + normal screen capture | The widget disappears from the user's own screenshots |
| Bending the wallpaper file only | Wrong as soon as another window is behind the widget |

## Costs

- Measured with integrated graphics: with a still background about 0.1% CPU and 0.5% GPU, with a constantly moving one about 1% CPU and 2.5% GPU; about 170 MB more memory (mostly the graphics driver)
- `MagSetImageScalingCallback` is deprecated and the blur API is undocumented; if Windows removes them, the widget falls back as above
- `QtOpenGL` must be included in the exe, which grows by 0.9 MB
