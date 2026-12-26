"""第一版 UI 的所有顏色與尺寸（CLAUDE.md §3.7）。數值只寫在這裡。

尺寸單位是 Qt 的邏輯像素；Windows 縮放（125%、150%）由 Qt 自動處理。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from usage_monitor.core.levels import Level


@dataclass(frozen=True)
class Palette:
    bg: str
    border: str
    handle: str
    divider: str
    text: str
    text_secondary: str
    text_dim: str
    seg_empty: str
    seg_error: str
    ok: str
    warn: str
    crit: str
    stale_ok: str
    stale_warn: str
    stale_crit: str
    error_text: str
    error_mark: str
    drag_border: str
    text_shadow: float = 0.0
    """文字周圍陰影的濃度；玻璃背景用。"""
    seg_edge: float = 0.0
    """大於 0 時空格子不填 seg_empty，只畫這個濃度的白色細邊；玻璃背景用。"""
    provider_titles: Mapping[str, str] = field(default_factory=lambda: {})
    """各服務的欄名顏色（provider id → 顏色）；沒列出的服務用 text_secondary。
    新增監控對象時先問維護者要什麼顏色，沒有指定就不用加。"""
    bright: bool = False
    """亮背景上的淺色玻璃：細邊和光暈用深色，圓環不加白色亮線。"""

    @property
    def edge(self) -> str:
        """玻璃上的細邊、圓環底、水滴和光暈。"""
        return "#30343a" if self.bright else "#ffffff"

    def title_color(self, provider_id: str) -> str:
        return self.provider_titles.get(provider_id, self.text_secondary)

    def level_color(self, level: Level, *, stale: bool = False) -> str:
        if stale:
            return {Level.OK: self.stale_ok, Level.WARN: self.stale_warn}.get(
                level, self.stale_crit
            )
        return {Level.OK: self.ok, Level.WARN: self.warn}.get(level, self.crit)


DARK = Palette(
    bg="#232428",
    border="#3a3c42",
    handle="#5b5f67",
    divider="#3a3c42",
    text="#e6e6e6",
    text_secondary="#a0a4ab",
    text_dim="#7c8088",
    seg_empty="#3b3e45",
    seg_error="#4a4d55",
    ok="#35c27a",
    warn="#f0b232",
    crit="#f05a46",
    stale_ok="#5f7d6c",
    stale_warn="#8a7a52",
    stale_crit="#8a5a52",
    error_text="#f08b7d",
    error_mark="#f05a46",
    drag_border="#7fb3ff",
    provider_titles={
        "claude": "#e08a5f",
        "codex": "#ffffff",
        "antigravity": "#5b9cff",
        "grok_build": "#b48cff",
    },
)

GLASS = Palette(
    # 玻璃底會透出後面的顏色，比 DARK 的底亮，所以文字全部調亮；不分深淺色主題（ADR 0013）
    bg="#0e1014",
    border="#3a3c42",
    handle="#c3c7ce",
    divider="#7c8088",
    text="#ffffff",
    text_secondary="#e2e5ea",
    text_dim="#cdd1d8",
    seg_empty="#17191d",  # 用不到：見 seg_edge
    seg_error="#8b8f98",
    ok="#3ddc8a",
    warn="#ffc53d",
    crit="#ff7a66",
    stale_ok="#86a896",
    stale_warn="#b3a171",
    stale_crit="#b5827a",
    error_text="#ffc2b8",
    error_mark="#ffc2b8",
    drag_border="#7fb3ff",
    text_shadow=0.16,
    seg_edge=0.45,
    provider_titles={
        "claude": "#ffc4a8",
        "codex": "#ffffff",
        "antigravity": "#b5d2ff",
        "grok_build": "#dccbff",
    },
)

GLASS_BRIGHT = Palette(
    # 後面大部分是亮的時候用（GLASS_METRICS.bright_*）；文字都很深，因為玻璃最暗會到 bright_floor
    bg="#ffffff",
    border="#d4d6db",
    handle="#5f6368",
    divider="#a4a9b1",
    text="#15171a",
    text_secondary="#33373d",
    text_dim="#454a52",
    seg_empty="#d9dbe0",  # 用不到：見 seg_edge
    seg_error="#8b8f98",
    ok="#1fa463",
    warn="#d98a00",
    crit="#e0382a",
    stale_ok="#7d9b89",
    stale_warn="#a8925a",
    stale_crit="#b0776d",
    error_text="#96180f",
    error_mark="#96180f",
    drag_border="#3b82f6",
    seg_edge=0.35,
    provider_titles={
        "claude": "#853610",
        "codex": "#15171a",
        "antigravity": "#174a9c",
        "grok_build": "#5b34b0",
    },
    bright=True,
)
BRIGHT_LEVEL_TEXT = {Level.OK: "#17542f", Level.WARN: "#6b4100"}
"""懸停卡的百分比在淺色玻璃上：進度條的顏色當文字太淡。"""

LIGHT = Palette(
    bg="#f3f3f3",
    border="#d4d6db",
    handle="#a0a4ab",
    divider="#d4d6db",
    text="#1f1f1f",
    text_secondary="#5f6368",
    text_dim="#9aa0a6",
    seg_empty="#d9dbe0",
    seg_error="#c4c7cc",
    ok="#2fb36f",
    warn="#e0a21f",
    crit="#e0483a",
    stale_ok="#9cb5a6",
    stale_warn="#cdbb8e",
    stale_crit="#cf9d95",
    error_text="#c5221f",
    error_mark="#e0483a",
    drag_border="#3b82f6",
    # 淺色底上白字看不到：Codex 改用最深的文字色，Claude 用深一點的橘色
    provider_titles={
        "claude": "#c25a2c",
        "codex": "#1f1f1f",
        "antigravity": "#1a5fd0",
        "grok_build": "#7a4fd6",
    },
)


@dataclass(frozen=True)
class Metrics:
    radius: int = 8
    border: int = 1
    handle_w: int = 3
    handle_pad_l: int = 10
    handle_pad_r: int = 10
    pad_r: int = 8
    pad_t: int = 6
    pad_b: int = 7
    title_h: int = 14
    title_px: int = 10
    row_h: int = 16
    row_px: int = 11
    label_w: int = 21
    """週期標籤的最小寬度；「30d」這類較寬的標籤會依實際寬度＋label_gap 撐開。"""
    label_gap: int = 4
    segments: int = 10
    seg_w: int = 6
    seg_h: int = 11
    seg_gap: int = 2
    seg_radius: int = 2
    bar_text_gap: int = 5
    text_slack: int = 4
    """文字後面留的空隙：欄寬 = 這一欄目前最長文字的實際寬度＋這個值（不貼齊邊框）。"""
    col_gap: int = 10
    """兩欄之間（分隔線兩側各一半）。"""
    badge_px: int = 8
    """欄名旁方案標籤（「PRO」）的字級；標籤是細框＋小字，顏色跟欄名一樣。"""
    badge_h: int = 11
    badge_pad: int = 3
    badge_gap: int = 4

    @property
    def bar_w(self) -> int:
        return self.segments * self.seg_w + (self.segments - 1) * self.seg_gap


METRICS = Metrics()


@dataclass(frozen=True)
class RingMetrics:
    """圓環版的尺寸（ADR 0014）。"""

    size: int = 24
    ring_w: float = 2.8
    inner_gap: float = 0.8
    inner_w: float = 1.2
    glass_track: float = 0.28
    """玻璃上圓環還沒填到的部分：白色的濃度。"""
    bright_track: float = 0.18
    """同上，淺色玻璃上深色的濃度。"""
    glow_size: int = 3
    """比 GLOW_SIZE 小：百分比離底邊只有 4px，光暈蓋到就看不清楚。"""
    logo_px: int = 9
    """再大的話會碰到內圈弧線。大小是維護者看預覽選的。"""
    letter_px: int = 9
    text_px: int = 9
    text_h: int = 9
    text_gap: int = 1
    pad_t: int = 3
    pad_b: int = 3
    """再小的話，百分比會碰到玻璃底部的亮邊，亮背景上對比不到 4.5。大小是維護者拉出來的。"""
    pad_r: int = 21
    col_gap: int = 18
    grip_pad_l: int = 16
    grip_w: int = 6
    grip_dot: float = 2.4
    grip_pad_r: int = 12
    upright_w: int = 40
    """直向（貼著螢幕左右邊緣）的寬度，跟橫向的高度一樣。"""
    upright_grip_t: int = 14
    upright_grip_b: int = 7
    upright_gap: int = 2
    upright_end: int = 9


RING_METRICS = RingMetrics()
RING_LIGHT = {
    "claude": "#ff8a4c",
    "codex": "#ffffff",
    "antigravity": "#4d9dff",
    "grok_build": "#a970ff",
}
"""玻璃樣式的圓環會發光：比欄名的顏色鮮豔（欄名是文字，要顧對比才調淡）。"""
RING_LIGHT_BRIGHT = {
    "claude": "#f0641e",
    "codex": "#15171a",
    "antigravity": "#1f74f0",
    "grok_build": "#8a45f5",
}
"""淺色玻璃上的圓環：太淡的顏色在白色上看不出來。"""
RING_LIGHT_WARN = "#ffcb2e"
RING_LIGHT_CRIT = "#ff5340"
RING_HALO = ((5.0, 0.10), (3.0, 0.16), (1.4, 0.26))
"""光暈：(比弧線寬多少, 濃度)。再寬會蓋到下面的百分比。"""
FLIP_HOLD_MS = 1200
"""按住拖出螢幕邊緣、停這麼久才換方向；只是調整位置時不會換（維護者選的）。"""
FLIP_STILL_PX = 10
"""停住時手會抖：移動不超過這麼多都算停著。"""
RING_TURNS = 2
RING_SPIN_MS = 2400
"""拿到新資料時，第一個圓環的外圈轉完 RING_TURNS 圈的時間；不一直轉，才不會分心又耗電。"""
RING_SPIN_STEP_MS = 300
"""所有圓環同時開始轉，每往右（直向是往下）一欄多轉這麼久，速度才會各不相同（維護者選的）。"""
RING_INNER_SPIN = 0.8
"""內圈轉完的時間是外圈的幾倍：比外圈快一點（維護者選的）。"""


@dataclass(frozen=True)
class GlassMetrics:
    """玻璃背景（ADR 0013）。改了要在各種背景重量文字對比。"""

    radius: float = 16
    bezel: float = 13
    """邊緣會彎曲的寬度。"""
    bezel_part: float = 0.225
    """邊緣最多佔高度的多少；長條版剛好用滿 bezel。"""
    bend: float = 30
    """最外緣彎多少。"""
    pad: float = 20
    """比小工具多抓一圈，模糊到邊緣時才有東西可以取。"""
    blur: float = 2.6
    tint: str = "#0e1014"
    tint_alpha: float = 0.40
    max_bright: float = 0.31
    """玻璃中間最亮到哪（0–1）：只壓太亮的背景，小字才讀得到。"""
    bright_tint: str = "#b9bfc9"
    bright_tint_alpha: float = 0.38
    """淺色玻璃：帶一點灰，不然在白色背景上看不出小工具在哪。"""
    bright_shade: float = 0.32
    """淺色玻璃邊緣的陰影和外框多深（0–1）。"""
    bright_lens: float = 1.7
    """淺色玻璃邊緣彎過來的畫面，明暗和顏色加強幾倍：亮背景本來就淡，不加強看不出折射。"""
    bright_floor: float = 0.84
    """淺色玻璃中間最暗到哪（0–1）：只提亮太暗的地方，深色字才讀得到。"""
    bright_on: float = 0.75
    """後面有這麼多是亮的，就換成淺色玻璃；少於 bright_off 才換回來，不會在交界處一直閃。"""
    bright_off: float = 0.55
    bright_level: float = 0.60
    """亮度（0–1）到多少算亮。"""
    bright_ms: int = 220
    """兩種玻璃之間淡入淡出的時間。"""


GLASS_METRICS = GlassMetrics()

BLUR_TINT = 0.68
"""模糊版（折射做不到時）底色的濃度；模糊不能只壓暗太亮的地方，只好整塊加深。"""
BLUR_EDGE = 0.30

GLOW_HOVER = 0.8
"""玻璃邊緣光暈的強度（0–1）：滑鼠移上去；拖曳時是 1。"""
GLOW_BRIGHT = 0.5
"""淺色玻璃的光暈是深色的，一樣濃的話像粗黑框，所以乘上這個。"""
GLOW_RING = 1.0
"""光暈最亮時邊框的不透明度。"""
GLOW_WIDTH = 1.5
GLOW_INNER = 0.75
"""光暈最亮時，緊貼邊框的地方加多少白；往內很快變淡，才不會蓋到字。"""
GLOW_SIZE = 6
"""光暈從邊框往內多遠；再大會蓋到欄名，亮背景上對比就不到 4.5。"""
GLOW_FADE_MS = 160

LIQUID_MS = 600
"""懸停卡從小工具長出來的時間（只有玻璃樣式）。"""
LIQUID_WOBBLE = 4.0
"""攤開後往兩邊多晃出去多少；要比懸停卡和小工具的間隔小，不然會被視窗切掉。"""

FONT_FAMILIES = ["Microsoft JhengHei UI", "Segoe UI"]

DIALOG_FONT_FAMILIES_ZH = ["Microsoft JhengHei", "Segoe UI"]
"""設定視窗在繁體中文時用微軟正黑體；英文沿用 FONT_FAMILIES。"""
DIALOG_FONT_WEIGHT = 700
"""設定視窗所有文字都用粗體（中英文皆同）。"""


@dataclass(frozen=True)
class DialogPalette:
    """設定視窗（畫板 5，Windows 11 風格）。"""

    window: str
    nav_selected: str
    card: str
    popup: str
    """下拉清單、選單：蓋在別的字上面，一定要不透明。"""
    card_border: str
    heat_idle: str
    """熱力圖沒有使用的格子；要比用得最少的格子還不顯眼。"""
    control: str
    control_border: str
    text: str
    text_secondary: str
    disabled_text: str
    """停用的選單項目（樣式表的 QWidget 文字色會蓋掉 Qt 預設的灰色）。"""
    accent: str
    """開關、滑桿、導覽列選取標記。"""
    accent_text: str
    switch_off_border: str
    ok_text: str
    error_text: str


DIALOG_DARK = DialogPalette(
    window="#202020",
    nav_selected="#2d2d2d",
    card="#2b2b2b",
    popup="#2b2b2b",
    card_border="#333333",
    heat_idle="#333333",
    control="#2d2d2d",
    control_border="#454545",
    text="#e6e6e6",
    text_secondary="#a0a4ab",
    disabled_text="#6b6e75",
    accent="#7fb3ff",
    accent_text="#10213a",
    switch_off_border="#9aa0a6",
    ok_text="#5fd39a",
    error_text="#f08b7d",
)

DIALOG_LIGHT = DialogPalette(
    window="#f3f3f3",
    nav_selected="#e9e9e9",
    card="#ffffff",
    popup="#ffffff",
    card_border="#e5e5e5",
    heat_idle="#e5e5e5",
    control="#fbfbfb",
    control_border="#d1d1d1",
    text="#1f1f1f",
    text_secondary="#5f6368",
    disabled_text="#a8abb0",
    accent="#0067c0",
    accent_text="#ffffff",
    switch_off_border="#868686",
    ok_text="#0f7b3f",
    error_text="#c5221f",
)

DIALOG_GLASS = DialogPalette(
    # 壓克力上的深色玻璃，不分深淺色主題（ADR 0013）；#AARRGGBB。改了要重量文字對比
    window="#700e1014",
    nav_selected="#28ffffff",
    card="#a00e1014",
    popup="#23262b",
    card_border="#40ffffff",
    heat_idle="#14ffffff",
    control="#1cffffff",
    control_border="#59ffffff",
    text="#ffffff",
    text_secondary="#d6dae0",
    disabled_text="#8b9098",
    accent="#8fbcff",
    accent_text="#10213a",
    switch_off_border="#c3c7ce",
    ok_text="#7fe3b0",
    error_text="#ffc2b8",
)

PANE_FILL = ((0.0, 0.20), (0.3, 0.10), (0.7, 0.08), (1.0, 0.17))
"""儀表板的玻璃（glass_panes.py）從上到下：(位置, 白色的不透明度)。

字在中間，太亮對比就不到 4.5；下面的強度都是乘上去的。"""
PANE_RIM = 0.9
"""玻璃邊緣最亮的地方（左上、左下）；往右漸漸變淡。"""
PANE_RADIUS = 14.0
PANE_CONTROL_RADIUS = 10.0
PANE_CARD = 0.4
"""大塊的卡片：太亮會蓋過裡面的內容。"""
PANE_CONTROL = 0.75
PANE_HOVER = 1.4
"""滑鼠停著或有鍵盤焦點的按鈕，比平常亮多少倍。"""
PANE_POPUP = 0.4
PANE_GLOW = 0.8
"""滑鼠停著的那一個整圈亮起來（0–1，同 GLOW_HOVER）：只把中間加亮的話，深色背景上看不出來。"""
PANE_GLOW_SIZE = 5
PANE_IN_USE = 1.25
"""使用中的版面樣本整圈亮起來：滑鼠停著時的幾倍，才不會比停著的那一個暗。"""
PANE_LIST_HOVER = 0.5
"""下拉清單滑鼠停著、還沒選的那一項；選取的是 1。"""
NAV_HOVER = 0.4
"""側邊欄滑鼠停著、還沒選的那一項。"""
NAV_SLIDE_MS = 440
NAV_FADE_MS = 140
POUR = (21.0, 12.0, 0.78)
"""切換鈕、版面樣本：選取的玻璃倒進另一格。前緣、後緣各追多快（越大越快），
後緣停下來時的回彈（1＝不彈，越小彈越多）。"""
LIST_POUR = (34.0, 20.0, 0.85)
"""下拉清單、選單：滑鼠停著的淡玻璃跟著滑鼠流。"""
SWAP_POUR = (10.5, 7.0, 0.85)
"""換順序時小工具的欄流到新位置；比較遠，所以慢一點才看得清楚。"""
SWAP_FILL = 0.10
SWAP_GLOW = 0.6
"""包著那一欄的水滴：裡面有多白、邊緣有多亮（0–1）。"""
SWAP_GLOW_SIZE = 2
"""每一層都要沿著水滴畫一次，再多就不順。"""
CARD_POUR = (9.5, 7.5, 0.9)
"""用量頁換順序時卡片流到新位置。"""
CARD_SMALL = 0.43
CARD_LANE = 0.255
"""錯身時縮到多小、往旁邊讓多遠（自己的寬或高的幾倍）。"""
CARD_EASE = 38.0
"""縮小和讓開多快跟上；越大越快。"""
CARD_MERGE = 11.0
CARD_BOW = 8.0
CARD_ROUND = 30.0
"""流動中的卡片：多近會黏在一起、四邊鼓出來多少、圓角多大。"""
CARD_EDGE = ((4.0, 0.10), (2.4, 0.20), (1.2, 0.55))
"""流動中的亮邊，由外圈往內：(多寬, 白色多濃)。"""
CARD_SPLIT = 30.0
"""離新位置剩多遠時開始分開。"""
CARD_COVERED = 0.35
"""被蓋住幾成時，內容完全淡掉。"""
POUR_NECK = 0.66
"""流動時兩格中間的細頸最多縮掉多少高度。"""
SWITCH_POUR = (17.0, 9.5, 0.55)
SWITCH_SIZE = (60, 34)
"""四周留 SWITCH_HALO 給光暈。"""
SWITCH_HALO = 5
SWITCH_GLOW = "#3d8bff"
"""開關打開時，從圓鈕透出來的光。"""
POPUP_GROW_MS = 460
"""下拉清單、選單像懸停卡一樣從按鈕長出來；比懸停卡快一點，才不用等。"""
POPUP_SHRINK_MS = 220
NAV_MAX_STEP = 0.02
"""儀表板動畫每一格最多前進幾秒：畫面卡住時接著播，不會跳到最後。"""

INTERVAL_CHOICES = (1, 2, 5, 10, 15, 30, 60)
"""設定視窗「更新間隔」的選項（分鐘）。"""

# 系統匣圖示（64×64 畫好再交給 Windows 縮小）
TRAY_SIZE = 64
TRAY_BG = "#2b2d31"
TRAY_TRACK = "#4a4d55"
TRAY_DOT_RED = "#f05a46"
TRAY_DOT_GRAY = "#9aa0a6"
TRAY_DOT_BLUE = "#7fb3ff"
"""有新版本（右下角）。"""

# 互動
SNAP_THRESHOLD = 12
SNAP_MARGIN = 8
HOVER_DELAY_MS = 500
HOUSEKEEPING_MS = 2_000
"""重設 TOPMOST、檢查全螢幕的間隔。"""
REPAINT_MS = 60_000
"""倒數文字重畫間隔（不打 API）。"""
OPACITY_CHOICES = (1.0, 0.9, 0.75, 0.6)
LAYOUT_CHOICES = (("bars", "layout_bars"), ("rings", "layout_rings"))
"""(widget.layout, 顯示名稱)：右鍵選單和「外觀」頁共用。"""
DIRECTION_CHOICES = ((False, "direction_row"), (True, "direction_column"))
"""(widget.upright, 顯示名稱)：圓環版的方向，右鍵選單和「外觀」頁共用。"""


def dialog_levels(dialog: DialogPalette) -> Palette:
    """儀表板圖表的綠／黃／紅：跟小工具同一組（淺色視窗用淺色主題的顏色）。"""
    if dialog == DIALOG_GLASS:
        return GLASS
    return LIGHT if dialog == DIALOG_LIGHT else DARK


KPI_HEIGHT = 78
"""用量頁數字卡那一列的最低高度（px）；文字換行時由儀表板依實際寬度加高。"""
HEADER_ROW_HEIGHT = 28
"""用量頁卡片標題列、「熱力圖｜5h 視窗」標題列的高度：有沒有切換鈕都一樣高，兩欄才對齊。"""
USAGE_BADGE_HEIGHT = 18
"""用量頁卡片標題旁的方案標籤高度（px）：固定高度、垂直置中，不被標題列撐成整列高。"""
OVERLAY_HEIGHT = 190
"""用量頁「跟前幾期比」圖的高度（px）。"""
OVERLAY_PAST_ALPHAS = (70, 120, 180)
"""疊圖前幾期的線：越舊越淡（最舊的在前）。"""
HOVER_TOLERANCE = 8
"""線圖滑鼠停留：游標和線的垂直距離在這以內（px）才算停在線上。"""
HOVER_DIM_ALPHA = 45
"""疊圖有一條線亮起時，其他線的不透明度（0–255）。"""
HOVER_HIGHLIGHT = "#ff9f43"
"""疊圖亮起的舊週期線、提示裡「▶」那一行的顏色（亮橘，維護者選的；本期亮起時仍是藍色）。"""
HOVER_PAST_WIDTH = 2.5
"""疊圖亮起的舊週期線粗細（平常 1.2）。"""
HOVER_CURRENT_WIDTH = 3.5
"""疊圖亮起的本期線粗細（平常 2.5）。"""
HOVER_PACE_WIDTH = 3.0
"""配速圖滑鼠停在線上時藍線的粗細（平常 2）。"""
HOVER_DOT_RADIUS = 3.0
DROP_LINE = "#7fb3ff"
"""用量頁拖拉卡片時的插入線（跟小工具拖拉外框同色）。"""
DROP_LINE_WIDTH = 3
DROP_SCROLL_EDGE = 40
"""拖拉卡片到捲動區上下這麼近（px）時自動捲動。"""
PACE_HEIGHT = 180
"""用量頁「本期配速」圖的高度（px）。"""
PACE_FUTURE_ALPHA = 28
"""配速圖「現在」之後那一段的淡底（0–255）。"""
HEAT_HEIGHT = 172
"""用量頁「熱力圖｜5h 視窗」的高度（px，8 列）。"""
HEAT_MIN_ALPHA = 60
"""熱力圖有用量的格子最淡的不透明度（0–255）；越接近顏色上限越深。"""
