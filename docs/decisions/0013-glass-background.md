# 0013. Optional glass background for the widget

- Date: 2026-12-25
- Status: accepted (experimental, off by default)

## Context

The maintainer wants the widget to look like a piece of glass: blurred, with the background bending at the edges, while the text stays readable on any wallpaper.

## Decision

- `widget.glass` in `settings.json`, default `false`, with a switch under Settings → General. While it's on, the opacity setting has no effect and its controls are disabled. The rest of the widget (layout, bars, interactions) doesn't change; only the background image and the text colors (`theme.GLASS`) do
- `platform/backdrop.py` captures what is behind the widget with the Windows Magnification API, leaving out the widget itself. `ui/widget/glass.py` draws the glass from it with an OpenGL shader, off screen
- Both run on one background thread: a capture waits for the next screen refresh (about 10 ms), which would block the UI. The finished image goes to the main thread through a Qt signal
- The thread runs only while the widget is visible: about 60 times a second while something changes, 10 times a second otherwise, and an unchanged background isn't drawn again
- Any failure (no OpenGL 3.3, capture not possible) is logged and the widget falls back to a plain blur drawn by Windows (`platform/blur.py`), then to its normal background when that isn't possible either (Windows 10, transparency effects off). The glass is tried again each time the widget is shown
- The glass is dark in both themes. The shader limits how bright it can get, so the text needs only a faint shadow; `tests/windows_only/test_glass_contrast.py` checks a contrast of at least 4.5 on several backgrounds
- Captured pixels stay in memory: never written to disk, logged or sent anywhere

## Reasons and alternatives

| Alternative | Why not |
| --- | --- |
| Windows Acrylic (public API) | Turns solid gray on frameless windows |
| Accent blur (undocumented API) | Works, but only blurs: no bending at the edges. Used as the fallback |
| `WDA_EXCLUDEFROMCAPTURE` + normal screen capture | The widget disappears from the user's own screenshots |
| Bending the wallpaper file only | Wrong as soon as another window is behind the widget |

## Costs

- Extra CPU and GPU work while the background changes or the widget is dragged
- `MagSetImageScalingCallback` is deprecated; and the blur API is undocumented; if Windows removes them, the widget falls back as above
- `QtOpenGL` must be included in the exe
