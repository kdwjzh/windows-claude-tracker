"""圓環版的 VM（ADR 0014）：外圈短週期、內圈長週期。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.levels import Level
from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.ui.viewmodel import RingVM, RowStyle, build_widget_vm

NOW = datetime(2026, 12, 25, 8, tzinfo=UTC)


def win(percent: float, label: str, hours: float = 2) -> Window:
    return Window(True, percent, NOW + timedelta(hours=hours), label)


def ring(
    session: Window, long: Window, error: PollError | None = None, *, pid: str = "claude", **kw
) -> RingVM:
    state = ProviderState(pid, Usage(session, long, NOW, **kw), error, error is not None, None)
    return build_widget_vm([(pid, pid.title())], {pid: state}, NOW).columns[0].ring


def test_outer_is_session_and_inner_is_long() -> None:
    assert ring(win(57, "5h"), win(72, "7d")) == RingVM(
        "C", "57%", 5.7, Level.OK, 7.2, Level.WARN, RowStyle.NORMAL
    )


def test_without_session_the_outer_ring_is_the_long_window() -> None:
    r = ring(Window(label="5h"), win(33, "30d"), pid="grok_build")
    assert (r.letter, r.text, r.filled, r.inner_level) == ("G", "33%", 3.3, None)


def test_antigravity_groups_show_the_highest_group() -> None:
    groups = (win(10, "Gem"), win(80, "C/G"))
    r = ring(Window(label="5h"), win(80, "7d"), pid="antigravity", scoped=groups)
    assert (r.text, r.level) == ("80%", Level.WARN)


def test_reset_passed_is_zero() -> None:
    r = ring(win(90, "5h", hours=-1), win(40, "7d"))
    assert (r.text, r.filled, r.inner_filled) == ("0%", 0, 4)


@pytest.mark.parametrize(
    ("error", "style", "text"),
    [
        (PollError(ErrKind.TRANSIENT, "x"), RowStyle.STALE, "57%"),
        (PollError(ErrKind.AUTH, "x", reason=ErrReason.EXPIRED), RowStyle.ERROR, "—"),
        (PollError(ErrKind.AUTH, "x", reason=ErrReason.NOT_RUNNING), RowStyle.EMPTY, "—"),
    ],
)
def test_failed_states(error: PollError, style: RowStyle, text: str) -> None:
    r = ring(win(57, "5h"), win(72, "7d"), error)
    assert (r.style, r.text) == (style, text)


def test_loading_and_letters_are_distinct() -> None:
    names = [("claude", "Claude"), ("codex", "Codex"), ("antigravity", "Antigravity")]
    names.append(("grok_build", "Grok Build"))
    rings = [c.ring for c in build_widget_vm(names, {}, NOW).columns]
    assert [r.letter for r in rings] == ["C", "X", "A", "G"]
    assert {(r.text, r.style) for r in rings} == {("—", RowStyle.EMPTY)}
