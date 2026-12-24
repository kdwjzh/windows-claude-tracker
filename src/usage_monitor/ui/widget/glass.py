"""玻璃背景：抓小工具後面的畫面，讓邊緣像透鏡一樣彎曲（ADR 0013）。

抓畫面和計算都在自己的執行緒，算好的圖用 signal 送回主執行緒給 painter 畫；
每抓一次要等螢幕更新約 10 ms，放在主執行緒會卡住介面。
"""

from __future__ import annotations

import logging
import math
import threading
import time

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QColor, QImage, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGL import (
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLTexture,
    QOpenGLVertexArrayObject,
)

from usage_monitor.platform.backdrop import BackdropCapture, Frame
from usage_monitor.ui.theme import GLASS_METRICS, GlassMetrics

log = logging.getLogger(__name__)

ACTIVE_SECONDS = 0.016
"""拖曳中或後面的畫面正在變。"""
IDLE_SECONDS = 0.1
IDLE_AFTER_SECONDS = 0.5
GIVE_UP_AFTER = 20
"""一開始連續這麼多次都抓不到就放棄（之後才抓不到，例如鎖定畫面，則沿用上一張）。"""

GL_TRIANGLES = 0x0004
GL_COLOR_BUFFER_BIT = 0x4000

VERTEX = """#version 330 core
out vec2 uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = vec2(p.x, 1.0 - p.y);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}"""

FRAGMENT = """#version 330 core
in vec2 uv;
out vec4 color;
uniform sampler2D back;
uniform vec2 size;      // 玻璃大小（邏輯像素）
uniform float pad, radius, bezel, bend, blur, tint, scale, maxBright;
uniform vec3 tintColor;

float sdf(vec2 p) {     // 圓角矩形的距離：負的在裡面
    vec2 q = abs(p) - size * 0.5 + radius;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}
vec3 take(vec2 p, float lod) {     // p 是離中心的位置；九個點的 mipmap 平均，便宜又夠平滑
    vec2 full = size + 2.0 * pad;
    vec3 sum = vec3(0.0);
    float stepSize = exp2(lod) * 0.75 / scale;
    for (int x = -1; x <= 1; x++)
        for (int y = -1; y <= 1; y++)
            sum += textureLod(back, (p + vec2(x, y) * stepSize) / full + 0.5, lod).rgb
                 * float((2 - abs(x)) * (2 - abs(y)));
    return sum / 16.0;
}
void main() {
    const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
    vec2 p = (uv - 0.5) * size;
    float d = sdf(p);
    vec2 e = vec2(0.5, 0.0);
    vec2 normal = normalize(
        vec2(sdf(p + e.xy) - sdf(p - e.xy), sdf(p + e.yx) - sdf(p - e.yx)) + 1e-5);
    float t = clamp(1.0 + d / bezel, 0.0, 1.0);          // 0＝平的中間，1＝最外緣
    float curve = 0.45 * t * t + 0.55 * (1.0 - sqrt(max(1.0 - t * t, 0.0)));  // 越靠邊彎得越快
    vec2 shift = -normal * curve * bend;
    float lod = max(blur + log2(scale) - 2.0 * t, 0.0);  // 邊緣比較清楚，才看得出彎曲
    vec3 c = vec3(take(p + shift * 0.86, lod).r,         // 三個顏色彎的程度不同＝色散
                  take(p + shift, lod).g,
                  take(p + shift * 1.14, lod).b);
    c = clamp(mix(vec3(dot(c, LUMA)), c, 1.5), 0.0, 1.0);  // 補飽和度，壓暗後才不會變灰
    c = mix(c, tintColor, tint * (1.0 - 0.6 * curve));
    float gray = dot(c, LUMA);                           // 太亮的背景平滑壓到 maxBright 以下，
    float knee = maxBright * 0.6;                        // 暗的不動；文字就不用重陰影
    float room = maxBright - knee;
    float wanted = gray < knee ? gray : knee + room * (1.0 - exp(-(gray - knee) / room));
    c *= mix(wanted / max(gray, 1e-4), 1.0, 0.55 * curve);
    float light = dot(normal, normalize(vec2(-0.6, -0.8)));  // 光從左上來
    float rim = smoothstep(-1.6, -0.4, d);
    c += rim * (0.10 + 0.60 * pow(max(light, 0.0), 2.0) + 0.32 * pow(max(-light, 0.0), 3.0));
    float alpha = clamp(0.5 - d * scale, 0.0, 1.0);
    color = vec4(clamp(c, 0.0, 1.0) * alpha, alpha);
}"""


def surface_format() -> QSurfaceFormat:
    f = QSurfaceFormat()
    f.setVersion(3, 3)
    f.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    return f


class GlassRenderer:
    """把抓到的畫面變成玻璃。建立、使用、關閉都要在同一個執行緒。"""

    def __init__(self, surface: QOffscreenSurface, m: GlassMetrics = GLASS_METRICS) -> None:
        self._m = m
        self._context = QOpenGLContext()
        self._context.setFormat(surface.format())
        if not self._context.create() or not self._context.makeCurrent(surface):
            raise OSError("建立 OpenGL 失敗")
        self._program = QOpenGLShaderProgram()
        kinds = QOpenGLShader.ShaderTypeBit
        if not (
            self._program.addShaderFromSourceCode(kinds.Vertex, VERTEX)
            and self._program.addShaderFromSourceCode(kinds.Fragment, FRAGMENT)
            and self._program.link()
        ):
            raise OSError(f"玻璃 shader 失敗：{self._program.log()}")
        self._vao = QOpenGLVertexArrayObject()
        self._vao.create()
        self._target: QOpenGLFramebufferObject | None = None

    def render(self, frame: Frame, width: int, height: int, scale: float) -> QImage:
        """`frame` 比玻璃每邊多 pad；width、height 是玻璃的實體像素。"""
        m = self._m
        size = QSize(width, height)
        if self._target is None or self._target.size() != size:
            self._target = QOpenGLFramebufferObject(size)
        source = QImage(
            frame.data, frame.width, frame.height, frame.stride, QImage.Format.Format_RGB32
        )
        texture = QOpenGLTexture(source, QOpenGLTexture.MipMapGeneration.GenerateMipMaps)
        texture.setMinMagFilters(
            QOpenGLTexture.Filter.LinearMipMapLinear, QOpenGLTexture.Filter.Linear
        )
        texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
        gl, program = self._context.functions(), self._program
        self._target.bind()
        gl.glViewport(0, 0, width, height)
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(GL_COLOR_BUFFER_BIT)
        program.bind()
        texture.bind(0)
        program.setUniformValue1i(program.uniformLocation("back"), 0)
        for name, value in (
            ("pad", m.pad), ("radius", m.radius), ("bezel", m.bezel), ("bend", m.bend),
            ("blur", m.blur), ("tint", m.tint_alpha), ("maxBright", m.max_bright), ("scale", scale),
        ):  # fmt: skip
            program.setUniformValue1f(program.uniformLocation(name), float(value))
        program.setUniformValue(program.uniformLocation("size"), width / scale, height / scale)
        tint = QColor(m.tint)
        program.setUniformValue(
            program.uniformLocation("tintColor"), tint.redF(), tint.greenF(), tint.blueF()
        )
        self._vao.bind()
        gl.glDrawArrays(GL_TRIANGLES, 0, 3)
        self._vao.release()
        texture.release()
        texture.destroy()
        program.release()
        image = self._target.toImage()
        self._target.release()
        return image

    def close(self) -> None:
        self._target = None
        self._vao.destroy()
        self._program.removeAllShaders()
        self._context.doneCurrent()


class GlassBackdrop(QObject):
    """小工具顯示時 start()、隱藏時 pause()；有新的玻璃圖就送 `ready`。

    從頭到尾用同一個執行緒：放大鏡元件同時只能有一個執行緒在用，
    隱藏時關掉、顯示時重開的話，新舊重疊之後就會一直失敗。
    """

    ready = Signal(QImage)
    failed = Signal()
    """這台電腦做不到：請改用模糊或一般背景。"""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._surface = QOffscreenSurface()  # Qt 規定要在主執行緒建立
        self._surface.setFormat(surface_format())
        self._surface.create()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._shown = threading.Event()
        self._thread: threading.Thread | None = None
        self._hwnd = 0

    def start(self, hwnd: int) -> None:
        """`hwnd` 要已經顯示在畫面上（見 BackdropCapture）。"""
        self._shown.set()
        running = self._thread is not None and self._thread.is_alive()
        if running and hwnd == self._hwnd and not self._stop.is_set():
            self._wake.set()
            return
        self.stop(wait=1)
        self._hwnd = hwnd
        self._stop, self._wake = threading.Event(), threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(hwnd, self._stop, self._wake), name="glass", daemon=True
        )
        self._thread.start()

    def wake(self) -> None:
        """小工具動了：馬上重抓，不等下一次。"""
        self._wake.set()

    def pause(self) -> None:
        """看不到小工具時不抓畫面。"""
        self._shown.clear()

    def stop(self, wait: float = 0) -> None:
        """`wait`：結束程式時等執行緒收拾完（秒）。"""
        self._stop.set()
        self._wake.set()
        if wait and self._thread is not None:
            self._thread.join(wait)

    def _run(self, hwnd: int, stop: threading.Event, wake: threading.Event) -> None:
        capture: BackdropCapture | None = None
        renderer: GlassRenderer | None = None
        try:
            capture = BackdropCapture(hwnd)
            renderer = GlassRenderer(self._surface)
            self._loop(capture, renderer, stop, wake)
        except Exception:  # 玻璃壞了只換背景，不能拖垮小工具
            log.warning("玻璃折射無法使用，改用模糊或一般背景", exc_info=True)
            if not stop.is_set():
                stop.set()  # 下次 start() 會開新的執行緒再試一次
                self.failed.emit()
        finally:
            if renderer is not None:
                renderer.close()
            if capture is not None:
                capture.close()

    def _loop(
        self,
        capture: BackdropCapture,
        renderer: GlassRenderer,
        stop: threading.Event,
        wake: threading.Event,
    ) -> None:
        last: tuple[Frame, tuple[int, int, int, int]] | None = None
        changed_at = time.monotonic()
        misses = 0
        while not stop.is_set():
            wake.clear()
            capture.pump()
            if not self._shown.is_set():
                last = None  # 再顯示時一定重畫一張
                wake.wait(IDLE_SECONDS)
                continue
            scale = capture.scale()
            x, y, width, height = rect = capture.window_rect()
            pad = math.ceil(GLASS_METRICS.pad * scale)
            frame = None
            if width > 0 and height > 0:
                frame = capture.grab(x - pad, y - pad, width + 2 * pad, height + 2 * pad)
            now = time.monotonic()
            if frame is None:
                misses += 1
                if last is None and misses >= GIVE_UP_AFTER:
                    raise OSError("抓不到小工具後面的畫面")
            elif last is None or frame != last[0]:  # 沒變就不重算
                image = renderer.render(frame, width, height, scale)
                if not stop.is_set():
                    self.ready.emit(image)
                last, changed_at = (frame, rect), now
            elif rect != last[1]:
                last, changed_at = (frame, rect), now
            active = now - changed_at < IDLE_AFTER_SECONDS
            wake.wait(ACTIVE_SECONDS if active else IDLE_SECONDS)
