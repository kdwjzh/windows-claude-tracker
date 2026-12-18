"""requests 實作的 Transport。

安全：token 只能送到 api.anthropic.com、chatgpt.com 與 api2.cursor.sh（Grok Build），
Antigravity 的 csrf token 只能送到 127.0.0.1（CLAUDE.md §5.1 第 4 條）；
帶 Authorization 的請求送往其他主機會直接拒絕；也不跟隨轉址，避免 token 被帶到別處。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import requests

from usage_monitor import __version__
from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.interfaces import Progress, Response

ALLOWED_HOSTS = frozenset({"api.anthropic.com", "chatgpt.com", "api2.cursor.sh"})
LOOPBACK = "127.0.0.1"
"""Antigravity 的本機 language server（CLAUDE.md §3.10）：只有這裡可以用 http。"""
USER_AGENT = f"usage-monitor/{__version__}"
CHUNK = 64 * 1024


def inject_truststore() -> None:
    """改用 Windows 憑證庫驗證 SSL（公司網路有 SSL 檢查時需要）。程式啟動時呼叫一次。"""
    try:
        import truststore
    except ImportError:  # pragma: no cover - 依賴一定會裝
        return
    truststore.inject_into_ssl()


def _check_destination(url: str, headers: Mapping[str, str]) -> None:
    parts = urlsplit(url)
    loopback = parts.hostname == LOOPBACK
    if parts.scheme != "https" and not (loopback and parts.scheme == "http"):
        raise ValueError(f"只允許 https：{parts.scheme}")
    names = {k.lower() for k in headers}
    if "authorization" in names and parts.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"不允許把 token 送到 {parts.hostname}")
    if "x-codeium-csrf-token" in names and not loopback:
        raise ValueError(f"不允許把 Antigravity token 送到 {parts.hostname}")


class RequestsTransport:
    def __init__(self, session: requests.Session | None = None) -> None:
        self._session = session or requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT

    def get(
        self,
        url: str,
        headers: Mapping[str, str],
        timeout: float,
        on_progress: Progress | None = None,
    ) -> Response:
        return self._request("GET", url, headers, None, timeout, on_progress)

    def post(self, url: str, headers: Mapping[str, str], json: Any, timeout: float) -> Response:
        return self._request("POST", url, headers, json, timeout)

    def _request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        json: Any,
        timeout: float,
        on_progress: Progress | None = None,
    ) -> Response:
        _check_destination(url, headers)
        try:
            # 本機請求不走 proxy：不然 csrf token 會被送到公司的 proxy
            proxies = {"http": None, "https": None} if urlsplit(url).hostname == LOOPBACK else None
            r = self._session.request(
                method, url, headers=dict(headers), json=json, timeout=timeout,
                allow_redirects=False, stream=on_progress is not None,
                proxies=proxies,  # pyright: ignore[reportArgumentType]  # None = 不用 proxy（requests 文件寫法）
            )  # fmt: skip
            if on_progress is not None and r.status_code == 200:
                body = _read_with_progress(r, on_progress)
            else:
                body = r.content
        except requests.Timeout as e:
            raise PollError(ErrKind.TRANSIENT, "連線逾時", reason=ErrReason.TIMEOUT) from e
        except requests.RequestException as e:
            # 例外訊息可能含 URL 或 header，只留型別名稱
            raise PollError(
                ErrKind.TRANSIENT, f"連線失敗：{type(e).__name__}", reason=ErrReason.NETWORK
            ) from e
        return Response(status=r.status_code, headers=dict(r.headers), body=body)


def _read_with_progress(r: requests.Response, on_progress: Progress) -> bytes:
    try:
        total: int | None = int(r.headers.get("Content-Length", ""))
    except ValueError:
        total = None
    chunks: list[bytes] = []
    received = 0
    on_progress(0, total)
    for chunk in r.iter_content(CHUNK):
        chunks.append(chunk)
        received += len(chunk)
        on_progress(received, total)
    return b"".join(chunks)
