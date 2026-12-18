from __future__ import annotations

import base64
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from desktop_fixtures import identity
from usage_monitor.providers.grok_build import credentials
from usage_monitor.providers.grok_build.credentials import (
    SAFE_STORAGE_PREFIX,
    GrokBuildCredentialSource,
    jwt_expiry,
)

EXP = datetime(2027, 2, 15, 15, 1, 12, tzinfo=UTC)


def jwt(exp: datetime = EXP) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": int(exp.timestamp())}).encode())
    return f"e30.{payload.decode().rstrip('=')}.c2ln"


def make_cursor_dir(path: Path, stored: str | bytes | None, *, key: bytes | None = None) -> Path:
    """假的 %APPDATA%\\Cursor：Local State（金鑰明文，配 identity 當 DPAPI）＋ state.vscdb。"""
    key = key or os.urandom(32)
    path.mkdir(parents=True, exist_ok=True)
    (path / "Local State").write_text(
        json.dumps({"os_crypt": {"encrypted_key": base64.b64encode(b"DPAPI" + key).decode()}}),
        encoding="utf-8",
    )
    db = path / "User" / "globalStorage" / "state.vscdb"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
    conn.execute("INSERT INTO ItemTable VALUES ('cursorAuth/refreshToken', 'never-read')")
    if stored is not None:
        conn.execute("INSERT INTO ItemTable VALUES (?, ?)", (credentials.TOKEN_KEY, stored))
    conn.commit()
    conn.close()
    return path


def encrypt(token: str, key: bytes) -> str:
    nonce = os.urandom(12)
    blob = b"v10" + nonce + AESGCM(key).encrypt(nonce, token.encode(), None)
    return SAFE_STORAGE_PREFIX + base64.b64encode(blob).decode()


def test_decrypts_the_safe_storage_token(tmp_path: Path) -> None:
    key = os.urandom(32)
    token = jwt()
    directory = make_cursor_dir(tmp_path / "Cursor", encrypt(token, key), key=key)
    read = GrokBuildCredentialSource(directory, identity).read()
    assert read is not None
    assert (read.value, read.expires_at, read.source) == (token, EXP, "grok_build")


def test_plain_jwt_from_builds_without_encryption(tmp_path: Path) -> None:
    token = jwt()
    directory = make_cursor_dir(tmp_path / "Cursor", token.encode())  # BLOB 欄位
    read = GrokBuildCredentialSource(directory, identity).read()
    assert read is not None and read.value == token


@pytest.mark.parametrize("stored", [None, "", "   "])
def test_no_token(tmp_path: Path, stored: str | None) -> None:
    directory = make_cursor_dir(tmp_path / "Cursor", stored)
    assert GrokBuildCredentialSource(directory, identity).read() is None


def test_missing_folder(tmp_path: Path) -> None:
    source = GrokBuildCredentialSource(tmp_path / "nope", identity)
    assert source.read() is None
    assert source.signature().endswith("|e3b0c44298fc1c14")  # 空字串的 SHA-256


def test_wrong_key_or_broken_local_state(tmp_path: Path) -> None:
    directory = make_cursor_dir(tmp_path / "Cursor", encrypt(jwt(), os.urandom(32)))
    assert GrokBuildCredentialSource(directory, identity).read() is None
    (directory / "Local State").write_text("{}", encoding="utf-8")
    assert GrokBuildCredentialSource(directory, identity).read() is None
    (directory / "Local State").unlink()
    assert GrokBuildCredentialSource(directory, identity).read() is None


def test_locked_database_is_read_from_a_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = jwt()
    directory = make_cursor_dir(tmp_path / "Cursor", token)
    real = credentials._query  # pyright: ignore[reportPrivateUsage]
    seen: list[Path] = []

    def locked_once(db: Path) -> str | None:
        seen.append(db)
        if len(seen) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(db)

    monkeypatch.setattr(credentials, "_query", locked_once)
    read = GrokBuildCredentialSource(directory, identity).read()
    assert read is not None and read.value == token
    assert seen[1] != seen[0] and not seen[1].exists()  # 讀複本，讀完就刪


def test_copy_failure_gives_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    directory = make_cursor_dir(tmp_path / "Cursor", jwt())

    def always_locked(db: Path) -> str | None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(credentials, "_query", always_locked)
    assert GrokBuildCredentialSource(directory, identity).read() is None


def test_signature_follows_the_stored_value_only(tmp_path: Path) -> None:
    directory = make_cursor_dir(tmp_path / "Cursor", "first")
    source = GrokBuildCredentialSource(directory, identity)
    before = source.signature()
    assert before == source.signature()
    conn = sqlite3.connect(source.database)
    conn.execute("INSERT INTO ItemTable VALUES (?, 'second')", (credentials.TOKEN_KEY,))
    conn.commit()
    conn.close()
    assert source.signature() != before
    assert "first" not in before


def test_jwt_expiry() -> None:
    assert jwt_expiry(jwt()) == int(EXP.timestamp())
    assert jwt_expiry("not-a-jwt") is None
    assert jwt_expiry("a.!!!.c") is None


def test_default_folder_is_under_roaming(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert GrokBuildCredentialSource().directory == tmp_path / "Cursor"
