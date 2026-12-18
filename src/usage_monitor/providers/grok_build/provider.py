"""GrokBuildProvider：本機 token → GetCurrentPeriodUsage（＋GetSandUsageStatus 查方案）→ Usage。"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import replace
from datetime import datetime, timedelta

from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.interfaces import Clock, Provider, Token, Transport
from usage_monitor.core.models import Usage, Window
from usage_monitor.providers.grok_build import api
from usage_monitor.providers.grok_build.credentials import GrokBuildCredentialSource
from usage_monitor.providers.grok_build.parse import SandStatus, parse_sand, parse_usage

log = logging.getLogger(__name__)

PROVIDER_ID = "grok_build"
DISPLAY_NAME = "Grok Build"
PLAN_TTL = timedelta(hours=24)
PLAN_RETRY = timedelta(hours=1)


class GrokBuildProvider:
    id = PROVIDER_ID
    display_name = DISPLAY_NAME

    def __init__(
        self, source: GrokBuildCredentialSource, transport: Transport, clock: Clock
    ) -> None:
        self._source = source
        self._transport = transport
        self._clock = clock
        self._source_label: str | None = None
        self._plan: str | None = None
        self._plan_key: str | None = None
        """查方案時用的 token 的 SHA-256（只在記憶體）；token 換了就重查。"""
        self._plan_due: datetime | None = None
        self._unified = False
        """上次 GetSandUsageStatus 說是整合方案：之後每次輪詢都改讀它的額度。"""

    def _token(self) -> Token:
        token = self._source.read()
        if token is None:
            self._source_label = None
            raise PollError(
                ErrKind.AUTH, "找不到 Grok Build 登入資訊", reason=ErrReason.NO_CREDENTIALS
            )
        self._source_label = token.source
        if token.is_expired(self._clock.now()):
            raise PollError(
                ErrKind.AUTH,
                "Grok Build 登入已過期，請開啟 Grok Build 讓它更新登入",
                reason=ErrReason.EXPIRED,
            )
        return token

    def _call(self, token: Token, method: str) -> object:
        resp = api.call(self._transport, token.value, method)
        try:
            return resp.json()
        except ValueError as e:
            raise PollError(
                ErrKind.TRANSIENT, "Grok Build 回應不是 JSON", reason=ErrReason.BAD_RESPONSE
            ) from e

    def _sand(self, token: Token) -> SandStatus:
        """查方案（以及是不是整合方案）；失敗丟 PollError。"""
        status = parse_sand(self._call(token, api.SAND_STATUS))
        self._plan = status.plan
        self._plan_key = hashlib.sha256(token.value.encode()).hexdigest()
        self._plan_due = self._clock.now() + PLAN_TTL
        self._unified = status.window is not None
        return status

    def _sand_cached(self, token: Token) -> SandStatus | None:
        """啟動時、換 token 時、之後每 24 小時查一次；失敗 1 小時後再試，不影響用量。"""
        now = self._clock.now()
        key = hashlib.sha256(token.value.encode()).hexdigest()
        if key == self._plan_key and self._plan_due is not None and now < self._plan_due:
            return None
        if key != self._plan_key:
            self._plan = None
        try:
            return self._sand(token)
        except Exception as e:  # 包含 PollError、格式錯誤；只記類型，不記內容
            log.debug("查不到 Grok Build 方案：%s", type(e).__name__)
            self._plan_key = key
            self._plan_due = now + PLAN_RETRY
            return None

    def _from_sand(self, status: SandStatus) -> Usage | None:
        if status.window is None:
            return None
        return Usage(
            session=Window(label="5h"),
            long=status.window,
            fetched_at=self._clock.now(),
            plan=status.plan,
        )

    def poll(self) -> Usage:
        token = self._token()
        if self._unified:
            usage = self._from_sand(self._sand(token))
            if usage is not None:
                return usage
        try:
            usage = parse_usage(self._call(token, api.CURRENT_PERIOD), self._clock.now())
        except PollError as e:
            # 整合方案的帳號可能沒有舊方案的用量：問一次 GetSandUsageStatus 再決定
            if e.reason is not ErrReason.BAD_RESPONSE:
                raise
            status = self._sand_cached(token)
            sand_usage = self._from_sand(status) if status else None
            if sand_usage is None:
                raise
            return sand_usage
        status = self._sand_cached(token)
        sand_usage = self._from_sand(status) if status else None
        return sand_usage or replace(usage, plan=self._plan)

    def credential_signature(self) -> str:
        return self._source.signature()

    def source_label(self) -> str | None:
        return self._source_label


def create(transport: Transport, clock: Clock) -> Provider:
    return GrokBuildProvider(GrokBuildCredentialSource(), transport, clock)
