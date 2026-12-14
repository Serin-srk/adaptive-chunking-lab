"""캐시 상한 · 지우는 규칙(안정성 S3 · 2026-11-30) — Docling 변환 캐시 · AI 답 캐시가 끝없이 커지지 않게.

- 언제: batch.py · pipeline.py 를 명령으로 시작할 때 한 번(처리 도중에는 안 지움)
- 무엇: 상한을 넘으면 오래 안 쓴 것부터(캐시를 읽을 때마다 수정 시각을 새로 함 → 수정 시각 = 마지막 사용) · 쓰다 끊긴 임시 파일(.tmp)은 1시간 지나면
- 상한(MB): `CHUNKING_LAB_DOCLING_CACHE_MB`(기본 10240) · `CHUNKING_LAB_AI_CACHE_MB`(기본 2048 — AI 답을 지우면 다시 부를 때 돈이 듦) · 0 이면 상한 없음
- 다른 실행이 읽는 중 지워도 읽는 쪽은 「캐시 없음」으로 처리(convert_cache · ai 가 FileNotFoundError 를 캐시 없음으로 봄)
"""
import os
import time
from pathlib import Path

from messages import t

DOCLING_MB = int(os.environ.get("CHUNKING_LAB_DOCLING_CACHE_MB", "10240"))
AI_MB = int(os.environ.get("CHUNKING_LAB_AI_CACHE_MB", "2048"))
TMP_AGE = 3600  # 초 — 이보다 오래된 임시 파일은 끊긴 쓰기의 찌꺼기


def trim(folder: str | Path, max_mb: int) -> dict:
    """{removed, tmp, mb} — 폴더가 없거나 「off」면 아무것도 안 함"""
    root = Path(folder)
    if str(folder) == "off" or not root.is_dir():
        return {"removed": 0, "tmp": 0, "mb": 0}
    now, tmp = time.time(), 0
    for p in root.rglob("*.tmp"):
        if now - p.stat().st_mtime > TMP_AGE:
            p.unlink(missing_ok=True)
            tmp += 1
    files = sorted(((p.stat().st_mtime, p.stat().st_size, p) for p in root.rglob("*.json")), key=lambda x: x[0])
    total, removed = sum(size for _, size, _ in files), 0
    for _, size, p in files:
        if not max_mb or total <= max_mb * 2**20:
            break
        p.unlink(missing_ok=True)
        total, removed = total - size, removed + 1
    return {"removed": removed, "tmp": tmp, "mb": total // 2**20}


def trim_all() -> dict:
    import ai
    import convert_cache
    got = {"docling": trim(convert_cache.CACHE, DOCLING_MB), "ai": trim(ai.CACHE, AI_MB)}
    if any(v["removed"] or v["tmp"] for v in got.values()):
        print(t("cache_trimmed", got=got), flush=True)
    return got
