"""玻璃上的文字在任何背景都要讀得到（對比 ≥ 4.5，WCAG AA）。

需要真的 OpenGL；測試用的 offscreen 平台沒有，所以在另一個程式裡用 windows 平台跑。
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.windows

NO_OPENGL = 77
SCRIPT = r"""
import itertools, math, sys
from PySide6.QtGui import QColor, QGuiApplication, QImage, QOffscreenSurface, QPainter
from usage_monitor.ui import theme
from usage_monitor.ui.widget.painter import paint_panel
from usage_monitor.platform.backdrop import Frame
from usage_monitor.ui.theme import GLASS, GLASS_METRICS
from usage_monitor.ui.widget.glass import GlassRenderer, surface_format

app = QGuiApplication(sys.argv)
surface = QOffscreenSurface()
surface.setFormat(surface_format())
surface.create()
try:
    renderer = GlassRenderer(surface)
except OSError as e:
    print(e)
    sys.exit(77)

def linear(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
def luminance(c):
    return 0.2126 * linear(c.redF()) + 0.7152 * linear(c.greenF()) + 0.0722 * linear(c.blueF())

SCALE = 2
pad = math.ceil(GLASS_METRICS.pad * SCALE)
common = [GLASS.text, GLASS.text_secondary, GLASS.text_dim, GLASS.error_text, GLASS.error_mark,
         *GLASS.provider_titles.values()]
# 視窗、大小、有文字的範圍（左、上、右、下留多少）、文字顏色、圓角；懸停卡的百分比用綠色和黃色寫
CASES = (("widget", 400, 59, (20, 8, 10, 9), common, None),
         ("card", 320, 140, (13, 15, 13, 12), [*common, GLASS.ok, GLASS.warn], None),
         ("rings", 163, 40, (34, 10, 21, 4), common, 20),
         ("upright", 40, 118, (6, 27, 6, 12), common, 20))
BACKS = ("white", "black", "#ffb400", "#fff3c4", "#5b9cff", "#f1d9d3", "stripes")
bad = 0
for case, name in itertools.product(CASES, BACKS):
    window, W, H, (left, top, right, bottom), texts, radius = case
    w, h = W * SCALE + 2 * pad, H * SCALE + 2 * pad
    darkest = min(luminance(QColor(c)) for c in texts)
    back = QImage(w, h, QImage.Format.Format_RGB32)
    back.fill(QColor("white" if name == "stripes" else name))
    if name == "stripes":
        p = QPainter(back)
        for x in range(0, w, 96):
            p.fillRect(x, 0, 48, h, QColor("#101820"))
        p.end()
    frame = Frame(bytes(back.constBits()), w, h, back.bytesPerLine())
    glass = renderer.render(frame, W * SCALE, H * SCALE, SCALE, radius)
    if radius:  # 圓環版的字離邊緣很近，連滑鼠移上去的光暈一起算
        lit = QImage(glass.size(), QImage.Format.Format_ARGB32_Premultiplied)
        lit.fill(0)
        lit.setDevicePixelRatio(SCALE)
        p = QPainter(lit)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_panel(p, W, H, GLASS, glass=glass, glow=theme.GLOW_HOVER, radius=radius,
                    glow_size=theme.RING_METRICS.glow_size)
        p.end()
        glass = lit
    brightest = max(luminance(glass.pixelColor(x, y))
                    for x in range(left * SCALE, (W - right) * SCALE, 5)
                    for y in range(top * SCALE, (H - bottom) * SCALE, 2))
    ratio = (darkest + 0.05) / (brightest + 0.05)
    print(f"{window} {name}: {ratio:.2f}")
    bad += ratio < 4.5
renderer.close()
sys.exit(1 if bad else 0)
"""


def test_text_is_readable_on_any_background() -> None:
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        env={**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode == NO_OPENGL:
        pytest.skip(f"這台電腦沒有 OpenGL 3.3：{result.stdout}")
    assert result.returncode == 0, result.stdout + result.stderr
