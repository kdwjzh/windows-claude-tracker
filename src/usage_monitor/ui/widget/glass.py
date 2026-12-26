"""玻璃背景：抓視窗（小工具、懸停卡、儀表板清單和選單）後面的畫面，邊緣像透鏡一樣彎曲（ADR 0013）。

抓畫面和計算都在自己的執行緒，算好的圖用 signal 送回主執行緒給 painter 畫；
每抓一次要等螢幕更新約 10 ms，放在主執行緒會卡住介面。
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QOffscreenSurface, QOpenGLContext, QSurfaceFormat, qGray
from PySide6.QtOpenGL import (
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLTexture,
    QOpenGLVertexArrayObject,
)
from PySide6.QtWidgets import QApplication, QWidget

from usage_monitor.platform import blur
from usage_monitor.platform.backdrop import BackdropCapture, Frame
from usage_monitor.ui.theme import GLASS, GLASS_BRIGHT, GLASS_METRICS, GlassMetrics, Palette
from usage_monitor.ui.widget.liquid import Growth, Shape, shape_at

log = logging.getLogger(__name__)

GLASS_START_MS = 50
"""等視窗真的顯示出來才開始抓畫面，不然「略過自己」會沒效（platform/backdrop.py）。"""

ACTIVE_SECONDS = 0.016
"""拖曳中或後面的畫面正在變。"""
IDLE_SECONDS = 0.1
IDLE_AFTER_SECONDS = 0.5
GIVE_UP_AFTER = 20
"""一開始連續這麼多次都抓不到就放棄（之後才抓不到，例如鎖定畫面，則沿用上一張）。"""

SWITCH_WAIT_MS = 400
"""換版面時最多隱形多久等新的玻璃圖。"""

SAMPLES_X, SAMPLES_Y = 16, 6
"""判斷後面亮不亮時縮成幾格。"""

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
uniform vec2 size;      // 視窗大小（邏輯像素）
uniform vec4 card, neck, widget;   // 左上右下，從視窗中心算；neck 是線段的兩端
uniform float neckWidth, merge, widgetRadius;   // merge 0＝只有卡片（見 liquid.py）
uniform float pad, radius, bezel, bend, blur, tint, scale, maxBright;
uniform float light, brightTint, brightFloor, brightShade, brightLens;   // light 1＝淺色玻璃
uniform vec3 tintColor, brightColor;
const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);

float box(vec2 p, vec4 b, float r) {     // 圓角矩形的距離：負的在裡面
    vec2 q = abs(p - (b.xy + b.zw) * 0.5) - (b.zw - b.xy) * 0.5 + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}
float melt(float a, float b) {     // 兩個形狀靠近時像水滴一樣融在一起
    float h = max(merge - abs(a - b), 0.0) / merge;
    return min(a, b) - h * h * merge * 0.25;
}
float sdf(vec2 p) {
    float d = box(p, card, radius);
    if (merge <= 0.0) return d;
    vec2 along = neck.zw - neck.xy;
    float t = clamp(dot(p - neck.xy, along) / max(dot(along, along), 1e-4), 0.0, 1.0);
    d = melt(d, length(p - neck.xy - along * t) - neckWidth);
    return melt(d, box(p, widget, widgetRadius));
}
vec3 darkGlass(vec3 c, float curve, float shine, float rim) {
    c = mix(c, tintColor, tint * (1.0 - 0.6 * curve));
    float gray = dot(c, LUMA);                           // 太亮的背景平滑壓到 maxBright 以下，
    float knee = maxBright * 0.6;                        // 暗的不動；文字就不用重陰影
    float room = maxBright - knee;
    float wanted = gray < knee ? gray : knee + room * (1.0 - exp(-(gray - knee) / room));
    c *= mix(wanted / max(gray, 1e-4), 1.0, 0.55 * curve);
    return c + rim * (0.10 + shine);
}
float lensAt(float curve) { return smoothstep(0.12, 0.55, curve); }   // 沒有文字的邊緣那一圈
vec3 brightGlass(vec3 c, float curve, float shine, float rim) {
    float lens = lensAt(curve);                          // 這一圈幾乎不蓋灰也不提亮，才看得到折射
    c = mix(c, brightColor, brightTint * (1.0 - 0.85 * lens));
    float gray = dot(c, LUMA);                           // 反過來：太暗的平滑提到 brightFloor 以上
    float knee = mix(brightFloor, 1.0, 0.4);
    float room = knee - brightFloor;
    float wanted = gray > knee ? gray : knee - room * (1.0 - exp(-(knee - gray) / room));
    c = mix(c, vec3(1.0), (wanted - gray) / max(1.0 - gray, 1e-4) * (1.0 - 0.9 * lens));
    c *= 1.0 - 0.7 * brightShade * curve;   // 白色上看不到亮邊，要靠陰影才有厚度
    return c + rim * (0.8 * shine - brightShade);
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
    float toLight = dot(normal, normalize(vec2(-0.6, -0.8)));  // 光從左上來
    float rim = smoothstep(-1.6, -0.4, d);
    float shine = 0.60 * pow(max(toLight, 0.0), 2.0) + 0.32 * pow(max(-toLight, 0.0), 3.0);
    if (light > 0.0) {
        vec3 around = take(p + shift, lod + 2.5);
        float more = mix(1.0, brightLens, light * lensAt(curve));
        c = clamp(around + (c - around) * more, 0.0, 1.0);
    }
    c = mix(darkGlass(c, curve, shine, rim), brightGlass(c, curve, shine, rim), light);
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

    def render(
        self,
        frame: Frame,
        width: int,
        height: int,
        scale: float,
        radius: float | None = None,
        growth: Growth | None = None,
        progress: float = 1.0,
        light: float = 0.0,
    ) -> QImage:
        """`frame` 比視窗每邊多 pad；width、height 是視窗的實體像素；`radius` 是邏輯像素。

        `growth`：玻璃不是整個視窗，而是長到 `progress`（0–1）的懸停卡。
        `light`：0＝深色玻璃，1＝亮背景上的淺色玻璃。
        """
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
        # 矮或窄的視窗（圓環版）邊緣要薄一點，不然亮邊會碰到字
        full = (0.0, 0.0, width / scale, height / scale)
        shape = shape_at(growth, progress) if growth else Shape(full)
        left, top, right, bottom = shape.card
        short = max(min(right - left, bottom - top), 4.0)  # 剛冒出來時很扁
        thin = min(1.0, m.bezel_part * short / m.bezel)
        corner = min(m.radius if radius is None else radius, short / 2)
        corner += (short / 2 - corner) * shape.roundness
        gl, program = self._context.functions(), self._program
        self._target.bind()
        gl.glViewport(0, 0, width, height)
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(GL_COLOR_BUFFER_BIT)
        program.bind()
        texture.bind(0)
        program.setUniformValue1i(program.uniformLocation("back"), 0)
        for name, value in (
            ("pad", m.pad), ("radius", corner),
            ("bezel", m.bezel * thin), ("bend", m.bend * thin),
            ("blur", m.blur), ("tint", m.tint_alpha), ("maxBright", m.max_bright), ("scale", scale),
            ("light", light), ("brightTint", m.bright_tint_alpha), ("brightFloor", m.bright_floor),
            ("brightShade", m.bright_shade), ("brightLens", m.bright_lens),
            ("neckWidth", shape.neck_width), ("merge", shape.merge),
            ("widgetRadius", growth.widget_radius if growth else 0),
        ):  # fmt: skip
            program.setUniformValue1f(program.uniformLocation(name), float(value))
        program.setUniformValue(program.uniformLocation("size"), full[2], full[3])
        cx, cy = full[2] / 2, full[3] / 2
        for name, box in (
            ("card", shape.card), ("neck", shape.neck),
            ("widget", growth.widget if growth else full),
        ):  # fmt: skip
            program.setUniformValue(
                program.uniformLocation(name), box[0] - cx, box[1] - cy, box[2] - cx, box[3] - cy
            )
        for name, value in (("tintColor", m.tint), ("brightColor", m.bright_tint)):
            c = QColor(value)
            program.setUniformValue(program.uniformLocation(name), c.redF(), c.greenF(), c.blueF())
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


def is_bright(frame: Frame, pad: int, was: bool, m: GlassMetrics = GLASS_METRICS) -> bool:
    """視窗後面（去掉多抓的 `pad`）是不是大部分是亮的；`was`：現在是不是淺色玻璃。"""
    image = QImage(frame.data, frame.width, frame.height, frame.stride, QImage.Format.Format_RGB32)
    inside = image.copy(pad, pad, frame.width - 2 * pad, frame.height - 2 * pad)
    small = inside.scaled(  # 先縮小：網頁上的字會跟白底平均，不會被當成暗的
        SAMPLES_X,
        SAMPLES_Y,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    lit = sum(
        qGray(small.pixel(x, y)) >= m.bright_level * 255
        for x in range(small.width())
        for y in range(small.height())
    )
    return lit >= (m.bright_off if was else m.bright_on) * SAMPLES_X * SAMPLES_Y


@dataclass
class _Pane:
    """一個視窗的抓取狀態。"""

    capture: BackdropCapture
    last: tuple[Frame, tuple[int, int, int, int]] | None = None
    changed_at: float = 0.0
    misses: int = 0
    growth: Growth | None = None
    grow_from: float | None = None
    """正在長出來：開始的時間（perf_counter）。"""
    progress: float = 1.0
    bright: bool = False
    light: float = 0.0
    """淺色玻璃淡入到哪（0–1），往 bright 走。"""
    looked_at: float = 0.0


class GlassBackdrop(QObject):
    """視窗顯示時 start()、隱藏時 pause()；有新的玻璃圖就送 `ready`。

    所有視窗共用一個執行緒，抓取元件也都留到 stop() 才一起關：放大鏡元件不能跨執行緒重疊，
    而且只要關掉其中一個，同時還在用的另一個也會跟著失敗。
    """

    ready = Signal(object, QImage, float, float)
    """(視窗的 hwnd, 玻璃圖, 長到哪 0–1, 淺色玻璃淡入到哪 0–1)"""
    failed = Signal()
    """這台電腦做不到：請改用模糊或一般背景。"""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._surface = QOffscreenSurface()  # Qt 規定要在主執行緒建立
        self._surface.setFormat(surface_format())
        self._surface.create()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._shown: set[int] = set()
        self._radius: dict[int, float | None] = {}
        self._growth: dict[int, Growth | None] = {}
        self._skip: dict[int, tuple[int, ...]] = {}
        self._adapt: dict[int, bool] = {}
        self._shrink: dict[int, int] = {}
        """正在縮回去的視窗：花多久（毫秒）。"""
        self._frame_time = 1 / max(QApplication.primaryScreen().refreshRate(), 30)
        self._fresh: set[int] = set()
        """剛顯示的視窗：後面的畫面就算沒變也一定重畫一張。"""
        self._broken = False
        self._thread: threading.Thread | None = None

    def start(
        self,
        hwnd: int,
        *,
        retry: bool = True,
        radius: float | None = None,
        growth: Growth | None = None,
        skip: tuple[int, ...] = (),
        adapt: bool = False,
    ) -> None:
        """`hwnd` 要已經顯示在畫面上（見 BackdropCapture）。`retry`：之前失敗過也再試一次。
        `radius`：圓角，None＝GLASS_METRICS 的。`growth`：從小工具長出來。
        `skip`：疊在上面、不要抓進去的視窗。`adapt`：亮背景上換成淺色玻璃。"""
        if self._broken and not retry:
            self.failed.emit()
            return
        self._radius[hwnd] = radius
        self._growth[hwnd] = growth
        self._skip[hwnd] = skip
        self._adapt[hwnd] = adapt
        self._shrink.pop(hwnd, None)
        self._fresh.add(hwnd)
        self._shown.add(hwnd)
        running = self._thread is not None and self._thread.is_alive()
        if running and not self._stop.is_set():
            self._wake.set()
            return
        self.stop(wait=1)
        self._broken = False
        self._stop, self._wake = threading.Event(), threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(self._stop, self._wake), name="glass", daemon=True
        )
        self._thread.start()

    def wake(self) -> None:
        """視窗動了：馬上重抓，不等下一次。"""
        self._wake.set()

    def pause(self, hwnd: int) -> None:
        """看不到這個視窗時不抓畫面。"""
        self._shown.discard(hwnd)
        self._shrink.pop(hwnd, None)

    def shrink(self, hwnd: int, ms: int) -> None:
        """縮回長出來的地方；`ready` 的進度到 0 就是縮完了，之後不再抓畫面。"""
        self._shrink[hwnd] = ms
        self._wake.set()

    def stop(self, wait: float = 0) -> None:
        """`wait`：結束程式時等執行緒收拾完（秒）。"""
        self._stop.set()
        self._wake.set()
        if wait and self._thread is not None:
            self._thread.join(wait)

    def _run(self, stop: threading.Event, wake: threading.Event) -> None:
        panes: dict[int, _Pane] = {}
        renderer: GlassRenderer | None = None
        try:
            renderer = GlassRenderer(self._surface)
            self._loop(panes, renderer, stop, wake)
        except Exception:  # 玻璃壞了只換背景，不能拖垮小工具
            log.warning("玻璃折射無法使用，改用模糊或一般背景", exc_info=True)
            if not stop.is_set():
                self._broken = True
                stop.set()  # 下次 start() 會開新的執行緒再試一次
                self.failed.emit()
        finally:
            if renderer is not None:
                renderer.close()
            for pane in panes.values():
                pane.capture.close()

    def _loop(
        self,
        panes: dict[int, _Pane],
        renderer: GlassRenderer,
        stop: threading.Event,
        wake: threading.Event,
    ) -> None:
        while not stop.is_set():
            wake.clear()
            active = False
            for hwnd in tuple(self._shown):
                pane = panes.get(hwnd)
                if pane is None:
                    pane = panes[hwnd] = _Pane(BackdropCapture(hwnd))
                if hwnd in self._fresh:
                    self._fresh.discard(hwnd)
                    pane.last, pane.misses = None, 0
                    pane.growth, pane.grow_from = self._growth.get(hwnd), None
                    pane.progress = 1.0
                    if skip := self._skip.get(hwnd):
                        pane.capture.skip(*skip)
                if hwnd in self._shrink:
                    self._fold(hwnd, pane, renderer, stop)
                    continue
                self._refresh(hwnd, pane, renderer, stop)
                self._grow(hwnd, pane, renderer, stop)
                active |= time.monotonic() - pane.changed_at < IDLE_AFTER_SECONDS
            for pane in panes.values():
                pane.capture.pump()
            wake.wait(ACTIVE_SECONDS if active else IDLE_SECONDS)

    def _grow(self, hwnd: int, pane: _Pane, renderer: GlassRenderer, stop: threading.Event) -> None:
        """把長出來的動畫播完。中間不抓畫面：每抓一次要 10 ms，再加上小工具的就不順了。"""
        while pane.last is not None and pane.grow_from is not None:
            if (
                stop.is_set()
                or hwnd not in self._shown
                or hwnd in self._fresh | self._shrink.keys()
            ):
                return
            began = time.perf_counter()
            ms = pane.growth.ms if pane.growth else 1
            pane.progress = progress = min(1.0, (began - pane.grow_from) * 1000 / ms)
            self._render(hwnd, pane, renderer, stop, progress)
            if progress >= 1:
                pane.grow_from = None
            # Event.wait 在 Windows 約 16 毫秒才醒一次，sleep 才夠準
            time.sleep(max(0.0, self._frame_time - (time.perf_counter() - began)))

    def _fold(self, hwnd: int, pane: _Pane, renderer: GlassRenderer, stop: threading.Event) -> None:
        """倒著播：從現在長到的地方縮回去。"""
        self._shown.discard(hwnd)
        started, first = time.perf_counter(), pane.progress
        while not stop.is_set() and (ms := self._shrink.get(hwnd)):
            began = time.perf_counter()
            progress = max(0.0, first - (began - started) * 1000 / ms)
            self._render(hwnd, pane, renderer, stop, progress)
            if progress <= 0:
                self._shrink.pop(hwnd, None)
            time.sleep(max(0.0, self._frame_time - (time.perf_counter() - began)))

    def _render(
        self,
        hwnd: int,
        pane: _Pane,
        renderer: GlassRenderer,
        stop: threading.Event,
        progress: float = 1.0,
    ) -> None:
        if pane.last is None:
            return
        frame, (_, _, width, height) = pane.last
        image = renderer.render(
            frame,
            width,
            height,
            pane.capture.scale(),
            self._radius.get(hwnd),
            pane.growth,
            progress,
            pane.light,
        )
        if not stop.is_set():
            self.ready.emit(hwnd, image, progress, pane.light)

    def _refresh(
        self, hwnd: int, pane: _Pane, renderer: GlassRenderer, stop: threading.Event
    ) -> None:
        capture = pane.capture
        scale = capture.scale()
        x, y, width, height = rect = capture.window_rect()
        pad = math.ceil(GLASS_METRICS.pad * scale)
        frame = None
        if width > 0 and height > 0:
            frame = capture.grab(x - pad, y - pad, width + 2 * pad, height + 2 * pad)
        if pane.last is None:
            pane.changed_at = time.monotonic()  # 第一張還沒好之前要抓快一點
        if frame is None:
            pane.misses += 1
            if pane.last is None and pane.misses >= GIVE_UP_AFTER:
                raise OSError("抓不到視窗後面的畫面")
            return
        old = pane.last
        changed = old is None or frame != old[0]
        if changed:
            pane.bright = self._adapt.get(hwnd, False) and is_bright(frame, pad, pane.bright)
        fading = self._fade(pane, at_once=old is None)
        if old is not None and not changed and not fading and rect == old[1]:
            return
        pane.last, pane.changed_at = (frame, rect), time.monotonic()
        if old is None and pane.growth is not None:
            pane.grow_from = time.perf_counter()  # 交給 _grow 畫
        elif changed or fading:  # 沒變就不重算
            self._render(hwnd, pane, renderer, stop)

    @staticmethod
    def _fade(pane: _Pane, *, at_once: bool) -> bool:
        """深色和淺色玻璃之間走一步；回傳有沒有變。"""
        now, target = time.perf_counter(), float(pane.bright)
        # 閒著時很久才看一次，所以一步最多走四分之一，不然會直接跳到底
        step = min((now - pane.looked_at) * 1000 / GLASS_METRICS.bright_ms, 0.25)
        pane.looked_at, before = now, pane.light
        if at_once:
            pane.light = target
        else:
            pane.light += max(-step, min(step, target - before))
        return pane.light != before


class WindowGlass(QObject):
    """一個視窗的玻璃背景：折射做不到就退到模糊，再不行就用一般背景。

    視窗在 showEvent／hideEvent／moveEvent 呼叫 shown()／hidden()／moved()，依狀態畫背景。
    """

    fell_back = Signal()
    """折射做不到，要改用模糊或一般背景了。"""
    drawn = Signal()
    """重畫過了：圖、進度或背景的種類可能變了。"""

    def __init__(self, window: QWidget, *, main: bool, adapt: bool = False) -> None:
        """`main`：小工具。隱藏時留著圖，再顯示才不會閃一下；失敗後每次顯示都再試折射。
        `adapt`：亮背景上換成淺色玻璃，文字要用 `palette`。"""
        super().__init__(window)
        self._window = window
        self._main = main
        self._adapt = adapt
        self._light = 0.0
        self._backdrop: GlassBackdrop | None = None
        self.image: QImage | None = None
        self.growth: Growth | None = None
        """視窗出現時從小工具長出來；顯示之前設定。"""
        self.progress = 1.0
        """長到哪（0–1）。"""
        self.skip: tuple[int, ...] = ()
        """疊在上面、不要抓進玻璃的視窗；顯示之前設定。"""
        self._leaving = False
        self.blurred = False
        """折射做不到，改由 Windows 模糊後面的畫面。"""
        self._failed = False
        self._radius: float | None = None
        self._switching = False
        self._switch_timer = QTimer(self)
        self._switch_timer.setSingleShot(True)
        self._switch_timer.setInterval(SWITCH_WAIT_MS)
        self._switch_timer.timeout.connect(self._reveal)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(GLASS_START_MS)
        self._timer.timeout.connect(self._start)

    @property
    def active(self) -> bool:
        return self.image is not None or self.blurred

    @property
    def palette(self) -> Palette:
        """玻璃上的顏色。玻璃淡入淡出，文字在一半時直接換：混色的話中間會看不見。"""
        return GLASS_BRIGHT if self.image is not None and self._light >= 0.5 else GLASS

    @property
    def waiting(self) -> bool:
        """第一張玻璃圖還在路上。"""
        return self._backdrop is not None and self.image is None and not self._failed

    @property
    def _hwnd(self) -> int:
        return int(self._window.winId())

    def attach(self, backdrop: GlassBackdrop | None) -> None:
        """None＝關掉玻璃。"""
        self._timer.stop()
        self._stop_blur()
        self.image = None
        self._failed = False
        self._backdrop = backdrop
        if backdrop is not None:
            backdrop.ready.connect(self._on_ready)
            backdrop.failed.connect(self._on_failed)
            self.shown()
        self._redraw()

    def set_radius(self, radius: float | None) -> None:
        """版面換了：用新的圓角重畫。"""
        if radius != self._radius:
            self._radius = radius
            self.shown()

    @contextmanager
    def switching(self) -> Iterator[None]:
        """小工具在裡面換大小和位置：先隱形，等新大小的玻璃圖好了才出現。

        不然會看到縮小的視窗裡還是舊畫面，或被拉扁的舊玻璃。
        """
        self._window.setWindowOpacity(0.0)
        try:
            yield
        finally:
            if self.image is not None and self._window.isVisible():
                self.image = None
                self._switching = True
                self._switch_timer.start()
                self._timer.stop()
                self._start()  # 視窗早就在畫面上了，不用再等
            else:
                self._reveal()

    def _reveal(self) -> None:
        self._switching = False
        self._switch_timer.stop()
        self._window.repaint()
        self._window.setWindowOpacity(1.0)

    def _fits(self, image: QImage) -> bool:
        """這張圖是不是現在的大小（換版面之前的圖可能還在路上）。"""
        ratio = self._window.devicePixelRatio()
        return (
            abs(image.width() - self._window.width() * ratio) <= 2
            and abs(image.height() - self._window.height() * ratio) <= 2
        )

    def leave(self, ms: int) -> bool:
        """縮回長出來的地方再隱藏視窗；沒有折射的玻璃時回傳 False，什麼都不做。"""
        if self._backdrop is None or self.image is None:
            return False
        self._leaving = True
        self._backdrop.shrink(self._hwnd, ms)
        return True

    def shown(self) -> None:
        self._leaving = False
        if self._backdrop is not None and self._window.isVisible():
            self._timer.start()

    def hidden(self) -> None:
        self._timer.stop()
        if self._backdrop is not None:
            self._backdrop.pause(self._hwnd)
            if not self._main:
                self.image = None  # 下次的位置和大小都可能不同
                self._redraw()

    def moved(self) -> None:
        if self._backdrop is not None:
            self._backdrop.wake()

    def _start(self) -> None:
        if self._backdrop is not None and self._window.isVisible():
            self._backdrop.start(
                self._hwnd,
                retry=self._main,
                radius=self._radius,
                growth=self.growth,
                skip=self.skip,
                adapt=self._adapt,
            )

    def _on_ready(
        self, hwnd: int, image: QImage, progress: float = 1.0, light: float = 0.0
    ) -> None:
        # 停掉或隱藏之後，可能還有一張在路上
        if self._switching and not self._fits(image):
            return
        if self._leaving and progress <= 0 and hwnd == self._hwnd:
            self._window.hide()
            return
        if self._backdrop is not None and hwnd == self._hwnd and self._window.isVisible():
            self._stop_blur()
            self._failed = False
            self.image, self.progress, self._light = image, progress, light
            self._redraw()

    def _on_failed(self) -> None:
        if self._backdrop is not None and self._window.isVisible():
            self.image = None
            self._failed = True
            self.fell_back.emit()
            self.blurred = blur.enable(self._hwnd)
            self._redraw()

    def _redraw(self) -> None:
        if self._switching:
            self._reveal()
            return
        if self._main:
            self._window.update()
            return
        # 再顯示時 Windows 會先秀出上次的內容，所以等玻璃時整個視窗要全透明，畫好才現身
        self._window.repaint()
        self._window.setWindowOpacity(0.0 if self.waiting else 1.0)
        self.drawn.emit()

    def _stop_blur(self) -> None:
        if self.blurred:
            blur.disable(self._hwnd)
            self.blurred = False
