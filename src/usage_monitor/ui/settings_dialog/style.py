"""設定視窗的 Qt 樣式表（顏色全部來自 theme.DialogPalette）。"""

from __future__ import annotations

from usage_monitor.core.i18n import Lang
from usage_monitor.ui.theme import (
    DIALOG_FONT_FAMILIES_ZH,
    DIALOG_FONT_WEIGHT,
    DIALOG_GLASS,
    FONT_FAMILIES,
    DialogPalette,
)


def font_families(lang: Lang) -> list[str]:
    return DIALOG_FONT_FAMILIES_ZH if lang is Lang.ZH_TW else FONT_FAMILIES


def stylesheet(p: DialogPalette, lang: Lang) -> str:
    families = ", ".join(f'"{f}"' for f in font_families(lang))
    bold = DIALOG_FONT_WEIGHT
    # 玻璃樣式的選取由 widgets.NavList 畫
    nav = "transparent" if p == DIALOG_GLASS else p.nav_selected
    nav_bar = "transparent" if p == DIALOG_GLASS else p.accent
    return f"""
    QWidget#settingsRoot {{ background: {p.window}; }}
    QWidget {{
        font-family: {families}; font-size: 14px; font-weight: {bold}; color: {p.text};
    }}
    QLabel {{ background: transparent; }}
    QMenu {{ background: {p.popup}; border: 1px solid {p.control_border}; padding: 4px; }}
    QMenu::item {{ padding: 6px 20px 6px 12px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {p.nav_selected}; }}
    QMenu::item:disabled {{ color: {p.disabled_text}; }}
    QMenu::separator {{ height: 1px; background: {p.control_border}; margin: 4px 6px; }}

    QListWidget#nav {{ background: transparent; border: none; outline: none; }}
    QListWidget#nav::item {{
        padding: 9px 14px; margin: 2px 0; border-radius: 6px;
        border-left: 3px solid transparent;
    }}
    QListWidget#nav::item:selected {{
        background: {nav}; color: {p.text}; border-left: 3px solid {nav_bar};
    }}
    QListWidget#nav::item:hover:!selected {{ background: {nav}; }}

    QScrollArea {{ background: transparent; border: none; }}
    QWidget#page {{ background: transparent; }}
    QLabel#pageTitle {{ font-size: 28px; }}
    QLabel#section {{ font-size: 14px; padding-top: 14px; }}

    QWidget#card {{
        background: {p.card}; border: 1px solid {p.card_border}; border-radius: 6px;
    }}
    QLabel#cardTitle {{ font-size: 14px; }}
    QLabel#subCardTitle {{ font-size: 12px; }}
    QLabel#cardSubtitle {{ font-size: 12px; color: {p.text_secondary}; }}
    QWidget#kpi {{
        background: {p.control}; border: 1px solid {p.card_border}; border-radius: 6px;
    }}
    QLabel#kpiValue {{ font-size: 20px; color: {p.text}; }}
    QToolButton#segment {{
        font-size: 12px; padding: 2px 10px; color: {p.text};
        background: {p.control}; border: 1px solid {p.control_border}; border-radius: 4px;
    }}
    QToolButton#segment:checked {{
        background: {p.accent}; color: {p.accent_text}; border-color: {p.accent};
    }}
    QLabel#statusOk {{ font-size: 12px; color: {p.ok_text}; }}
    QLabel#statusError {{ font-size: 12px; color: {p.error_text}; }}
    QLabel#switchLabel, QLabel#valueLabel {{ color: {p.text}; }}
    QLabel#hotkeyBox {{
        background: {p.control}; border: 1px solid {p.control_border}; border-radius: 4px;
        padding: 5px 12px;
    }}

    QComboBox, QPushButton {{
        background: {p.control}; border: 1px solid {p.control_border}; border-radius: 4px;
        padding: 6px 12px; min-height: 20px;
    }}
    QPushButton:hover, QComboBox:hover {{ border-color: {p.accent}; }}
    QComboBox QAbstractItemView {{
        background: {p.popup}; border: 1px solid {p.control_border};
        selection-background-color: {p.nav_selected}; selection-color: {p.text};
    }}

    QSlider::groove:horizontal {{
        height: 4px; background: {p.control_border}; border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{ background: {p.accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        background: {p.accent}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
    }}
    """
