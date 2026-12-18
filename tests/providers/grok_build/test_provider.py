from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from fakes import FakeClock, FakeTransport
from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.interfaces import Response, Token
from usage_monitor.providers import registry
from usage_monitor.providers.grok_build import api
from usage_monitor.providers.grok_build.credentials import GrokBuildCredentialSource
from usage_monitor.providers.grok_build.provider import GrokBuildProvider, create

NOW = datetime(2026, 12, 18, 3, tzinfo=UTC)
FIXTURES = Path(__file__).parents[2] / "fixtures" / "grok_build"
CURRENT = (FIXTURES / "current_period.json").read_bytes()
SAND_FREE = (FIXTURES / "sand_free.json").read_bytes()
SAND_UNIFIED = json.dumps(
    {"cursorPlanName": "Pro", "usagePercent": 30, "nextResetTimestampUtc": "2026-12-24T00:00:00Z"}
).encode()
CURRENT_URL = f"{api.BASE_URL}/{api.CURRENT_PERIOD}"
SAND_URL = f"{api.BASE_URL}/{api.SAND_STATUS}"


class StubSource(GrokBuildCredentialSource):
    def __init__(self, token: Token | None) -> None:
        super().__init__(Path("unused"))
        self.token = token

    def read(self) -> Token | None:
        return self.token

    def signature(self) -> str:
        return f"sig-{self.token.value if self.token else None}"


def token(value: str = "tok-1", expires: datetime | None = NOW + timedelta(days=30)) -> Token:
    return Token(value, expires_at=expires, source="grok_build")


def make(transport: FakeTransport, tok: Token | None = None) -> GrokBuildProvider:
    return GrokBuildProvider(StubSource(tok or token()), transport, FakeClock(NOW))


def test_poll_reads_usage_then_plan() -> None:
    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, Response(200, body=CURRENT))
        .add("POST", SAND_URL, Response(200, body=SAND_FREE))
    )
    p = make(transport)
    usage = p.poll()
    assert (usage.long.percent, usage.long.label, usage.plan) == (50, "30d", "Free")
    assert [c.url for c in transport.calls] == [CURRENT_URL, SAND_URL]
    assert transport.calls[0].headers == {
        "Authorization": "Bearer tok-1",
        "Content-Type": "application/json",
        "Connect-Protocol-Version": "1",
    }
    assert (transport.calls[0].json, transport.calls[0].timeout) == ({}, 30)
    assert p.source_label() == "grok_build"
    assert p.credential_signature() == "sig-tok-1"


def test_plan_is_looked_up_once_a_day_and_again_for_a_new_token() -> None:
    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, *[Response(200, body=CURRENT)] * 4)
        .add("POST", SAND_URL, *[Response(200, body=SAND_FREE)] * 3)
    )
    source = StubSource(token())
    clock = FakeClock(NOW)
    p = GrokBuildProvider(source, transport, clock)
    p.poll()
    assert p.poll().plan == "Free"  # 24 小時內不再查
    clock.advance(hours=25)
    p.poll()
    source.token = token("tok-2")
    p.poll()
    assert [c.url for c in transport.calls].count(SAND_URL) == 3


def test_plan_failure_only_empties_the_badge_and_retries_in_an_hour() -> None:
    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, *[Response(200, body=CURRENT)] * 3)
        .add("POST", SAND_URL, Response(500), Response(200, body=SAND_FREE))
    )
    clock = FakeClock(NOW)
    p = GrokBuildProvider(StubSource(token()), transport, clock)
    assert p.poll().plan is None
    assert p.poll().plan is None  # 1 小時內不重試
    clock.advance(hours=1)
    assert p.poll().plan == "Free"


def test_unified_plan_switches_to_the_sand_pool() -> None:
    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, Response(200, body=CURRENT))
        .add("POST", SAND_URL, Response(200, body=SAND_UNIFIED), Response(200, body=SAND_UNIFIED))
    )
    p = make(transport)
    first = p.poll()
    assert (first.long.percent, first.plan, first.scoped) == (30, "Pro", ())
    assert first.session.available is False
    second = p.poll()  # 之後只問 GetSandUsageStatus
    assert second.long.percent == 30
    assert [c.url for c in transport.calls] == [CURRENT_URL, SAND_URL, SAND_URL]


def test_unified_plan_back_to_legacy() -> None:
    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, Response(200, body=CURRENT), Response(200, body=CURRENT))
        .add("POST", SAND_URL, Response(200, body=SAND_UNIFIED), Response(200, body=SAND_FREE))
    )
    p = make(transport)
    p.poll()
    usage = p.poll()
    assert (usage.long.percent, usage.plan) == (50, "Free")


def test_no_legacy_usage_asks_sand_before_failing() -> None:
    empty = json.dumps({"enabled": False}).encode()
    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, Response(200, body=empty), Response(200, body=empty))
        .add("POST", SAND_URL, Response(200, body=SAND_UNIFIED))
    )
    assert make(transport).poll().long.percent == 30

    transport = (
        FakeTransport()
        .add("POST", CURRENT_URL, Response(200, body=empty))
        .add("POST", SAND_URL, Response(200, body=SAND_FREE))
    )
    with pytest.raises(PollError) as e:
        make(transport).poll()
    assert e.value.reason is ErrReason.BAD_RESPONSE


def test_not_json_is_transient() -> None:
    transport = FakeTransport().add("POST", CURRENT_URL, Response(200, body=b"<html>"))
    transport.add("POST", SAND_URL, Response(200, body=SAND_FREE))
    with pytest.raises(PollError) as e:
        make(transport).poll()
    assert (e.value.kind, e.value.reason) == (ErrKind.TRANSIENT, ErrReason.BAD_RESPONSE)


def test_no_token_and_expired_token() -> None:
    p = GrokBuildProvider(StubSource(None), FakeTransport(), FakeClock(NOW))
    with pytest.raises(PollError) as e:
        p.poll()
    assert (e.value.kind, e.value.reason, p.source_label()) == (
        ErrKind.AUTH,
        ErrReason.NO_CREDENTIALS,
        None,
    )
    transport = FakeTransport()
    with pytest.raises(PollError) as e:
        make(transport, token(expires=NOW)).poll()
    assert (e.value.kind, e.value.reason) == (ErrKind.AUTH, ErrReason.EXPIRED)
    assert transport.calls == []


@pytest.mark.parametrize(
    ("status", "kind", "reason"),
    [
        (401, ErrKind.AUTH, ErrReason.REJECTED),
        (403, ErrKind.AUTH, ErrReason.REJECTED),
        (429, ErrKind.TRANSIENT, ErrReason.RATE_LIMITED),
        (503, ErrKind.TRANSIENT, ErrReason.SERVER),
        (404, ErrKind.TRANSIENT, ErrReason.BAD_RESPONSE),
        (302, ErrKind.TRANSIENT, ErrReason.BAD_RESPONSE),
    ],
)
def test_http_errors(status: int, kind: ErrKind, reason: ErrReason) -> None:
    transport = FakeTransport().add(
        "POST", CURRENT_URL, Response(status, headers={"Retry-After": "120"})
    )
    transport.add("POST", SAND_URL, Response(200, body=SAND_FREE))
    with pytest.raises(PollError) as e:
        make(transport).poll()
    assert (e.value.kind, e.value.reason, e.value.status) == (kind, reason, status)
    if status == 429:
        assert e.value.retry_after == 120


def test_retry_after_ignores_bad_values() -> None:
    assert api.retry_after(Response(429, headers={"Retry-After": "soon"})) is None
    assert api.retry_after(Response(429, headers={"Retry-After": "-1"})) is None


def test_registered() -> None:
    assert "grok_build" in registry.available()
    p = create(FakeTransport(), FakeClock(NOW))
    assert (p.id, p.display_name) == ("grok_build", "Grok Build")
