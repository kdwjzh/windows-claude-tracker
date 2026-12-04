"""pre-commit：要提交的檔案裡不能出現維護者的私人字詞（真名、email 等）。

字詞清單放在 `.git/info/private-words`（一行一個，# 開頭是註解，不分大小寫），
這個檔案不會被推送，所以名字不會因為檢查本身而公開。沒有清單時直接通過
（CI 與其他貢獻者的電腦）。

gitleaks 只認得 token、密碼這類密鑰，認不得人名：2026-12-04 發現有 4 處註解
寫了維護者的名字，其中 3 處早已推上公開的 repo。

python scripts/check_private_words.py <檔案>...   # 找到時結束代碼 1
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def words_file() -> Path:
    out = subprocess.run(
        ["git", "rev-parse", "--git-path", "info/private-words"],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    return Path(out.stdout.strip())


def load_words(path: Path) -> list[str]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [w.strip().lower() for w in lines if w.strip() and not w.lstrip().startswith("#")]


def find(words: list[str], files: list[Path]) -> list[str]:
    """回傳「檔案:行號」清單；不印出字詞本身之外的內容。"""
    hits: list[str] = []
    for file in files:
        try:
            text = file.read_bytes().decode("utf-8", errors="ignore").lower()
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if any(word in line for word in words):
                hits.append(f"{file}:{number}")
    return hits


def main(argv: list[str]) -> int:
    words = load_words(words_file())
    if not words:
        return 0
    hits = find(words, [Path(a) for a in argv])
    for hit in hits:
        print(f"{hit}: 出現私人字詞（.git/info/private-words），請改成「維護者」或 kdwjzh")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
