"""캐시 상한 · 지우는 규칙(안정성 S3)"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cache_trim  # noqa: E402


def test_trim_removes_least_recently_used_first_and_old_temp_files(tmp_path):
    now = time.time()
    for i, name in enumerate(["old", "mid", "new"]):  # 1MB 씩 · 오래 안 쓴 순서 old → mid → new
        p = tmp_path / "role" / f"{name}.json"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"x" * 2**20)
        os.utime(p, (now - 300 + i * 100, now - 300 + i * 100))
    stale, fresh = tmp_path / "a.tmp", tmp_path / "b.tmp"
    stale.write_text("x"), fresh.write_text("x")
    os.utime(stale, (now - 7200, now - 7200))
    got = cache_trim.trim(tmp_path, 2)
    assert got == {"removed": 1, "tmp": 1, "mb": 2}
    assert sorted(p.stem for p in tmp_path.rglob("*.json")) == ["mid", "new"] and fresh.exists() and not stale.exists()
    assert cache_trim.trim(tmp_path, 0)["removed"] == 0                       # 0 = 상한 없음
    assert cache_trim.trim("off", 1) == {"removed": 0, "tmp": 0, "mb": 0}       # 캐시를 안 쓰면 아무것도
