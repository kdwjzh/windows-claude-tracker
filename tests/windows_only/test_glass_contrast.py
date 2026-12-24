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
import math, sys
from PySide6.QtGui import QColor, QGuiApplication, QImage, QOffscreenSurface, QPainter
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

W, H, SCALE = 400, 59, 2
pad = math.ceil(GLASS_METRICS.pad * SCALE)
w, h = W * SCALE + 2 * pad, H * SCALE + 2 * pad
texts = [GLASS.text, GLASS.text_secondary, GLASS.text_dim, GLASS.error_text, GLASS.error_mark,
         *GLASS.provider_titles.values()]
darkest = min(luminance(QColor(c)) for c in texts)
bad = 0
for name in ("white", "black", "#ffb400", "#fff3c4", "#5b9cff", "#f1d9d3", "stripes"):
    back = QImage(w, h, QImage.Format.Format_RGB32)
    back.fill(QColor("white" if name == "stripes" else name))
    if name == "stripes":
        p = QPainter(back)
        for x in range(0, w, 96):
            p.fillRect(x, 0, 48, h, QColor("#101820"))
        p.end()
    frame = Frame(bytes(back.constBits()), w, h, back.bytesPerLine())
    glass = renderer.render(frame, W * SCALE, H * SCALE, SCALE)
    brightest = max(luminance(glass.pixelColor(x, y))
                    for x in range(20 * SCALE, (W - 10) * SCALE, 5)
                    for y in range(8 * SCALE, (H - 9) * SCALE, 2))
    ratio = (darkest + 0.05) / (brightest + 0.05)
    print(f"{name}: {ratio:.2f}")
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
