"""Grok Build（前 Cursor）存在本機的登入 token（CLAUDE.md §3.11）。

%APPDATA%\\Cursor\\User\\globalStorage\\state.vscdb 的 `cursorAuth/accessToken`；
`cursor-safe-storage:v1:` 開頭的是 OSCrypt v10 密文，金鑰在 %APPDATA%\\Cursor\\Local State。
只讀不寫；refresh token 絕不讀。任何讀檔或解密失敗都回傳 None 並記 debug log。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import shutil
import sqlite3
import tempfile
from collections.abc import Callable
from pathlib import Path

from usage_monitor.core.interfaces import Token
from usage_monitor.core.json_access import as_dict, as_str, parse_unix
from usage_monitor.platform import oscrypt, paths

log = logging.getLogger(__name__)

SOURCE_NAME = "grok_build"
TOKEN_KEY = "cursorAuth/accessToken"
SAFE_STORAGE_PREFIX = "cursor-safe-storage:v1:"


def data_dir() -> Path:
    return paths.roaming() / "Cursor"


def jwt_expiry(token: str) -> object:
    """JWT payload 的 `exp`（Unix 秒）；不是 JWT 或解不開時 None。只讀到期時間，不驗簽。"""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        data = as_dict(json.loads(base64.urlsafe_b64decode(payload)))
    except (binascii.Error, ValueError):
        return None
    return (data or {}).get("exp")


def _query(db: Path) -> str | None:
    # 唯讀開啟：絕不改 Grok Build 的檔案
    conn = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=2)
    try:
        row = conn.execute("SELECT value FROM ItemTable WHERE key = ?", (TOKEN_KEY,)).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    value: object = row[0]
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return as_str(value)


def read_stored(db: Path) -> str | None:
    """資料庫裡存的原始值（可能是密文）。Grok Build 開著時被鎖住就複製一份再讀。"""
    if not db.is_file():
        return None
    try:
        return _query(db)
    except sqlite3.Error as e:
        log.debug("Grok Build 資料庫直接讀取失敗（%s），改讀複本", type(e).__name__)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / db.name
            shutil.copyfile(db, copy)
            for suffix in ("-wal", "-shm"):
                extra = db.with_name(db.name + suffix)
                if extra.is_file():
                    shutil.copyfile(extra, copy.with_name(copy.name + suffix))
            return _query(copy)
    except (OSError, sqlite3.Error) as e:
        log.debug("Grok Build 資料庫複本讀取失敗：%s", type(e).__name__)
        return None


def decode_stored(stored: str, directory: Path, unprotect: Callable[[bytes], bytes]) -> str | None:
    """密文用 Local State 的金鑰解開；沒加密的舊版直接就是 JWT。"""
    if not stored.startswith(SAFE_STORAGE_PREFIX):
        return stored.strip() or None
    try:
        state = as_dict(json.loads((directory / "Local State").read_text(encoding="utf-8")))
        encrypted = as_str((as_dict((state or {}).get("os_crypt")) or {}).get("encrypted_key"))
        if not encrypted:
            return None
        key = oscrypt.unwrap_key(encrypted, unprotect)
        value = oscrypt.decrypt_v10(stored[len(SAFE_STORAGE_PREFIX) :], key).decode("utf-8")
    except (OSError, ValueError, UnicodeDecodeError) as e:
        log.debug("Grok Build token 解不開：%s", type(e).__name__)
        return None
    return value.strip() or None


class GrokBuildCredentialSource:
    name = SOURCE_NAME

    def __init__(
        self,
        directory: Path | None = None,
        unprotect: Callable[[bytes], bytes] = oscrypt.dpapi_unprotect,
    ) -> None:
        self._directory = directory
        self._unprotect = unprotect

    @property
    def directory(self) -> Path:
        return self._directory or data_dir()

    @property
    def database(self) -> Path:
        return self.directory / "User" / "globalStorage" / "state.vscdb"

    def read(self) -> Token | None:
        stored = read_stored(self.database)
        if not stored:
            return None
        value = decode_stored(stored, self.directory, self._unprotect)
        if not value:
            return None
        return Token(value, expires_at=parse_unix(jwt_expiry(value)), source=self.name)

    def signature(self) -> str:
        """存著的值（密文）的 SHA-256：Grok Build 換 token 時才會變，不看檔案 mtime。"""
        stored = read_stored(self.database) or ""
        return f"{self.database}|{hashlib.sha256(stored.encode()).hexdigest()[:16]}"
