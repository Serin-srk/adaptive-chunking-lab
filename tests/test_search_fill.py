"""실제 검색은 묶음 수가 아니라 예산(2,000토큰)까지 채움 — 평가 규칙 ① 운영 조건(decisions 2026-11-25) · 2026-12-03 R23 q01 이 6위에서 잘렸음"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import search  # noqa: E402


def doc(n: int, tokens: int) -> dict:
    return {"name": "d", "meta": {}, "around": None, "rows": [{"id": i, "send": f"조각{i}", "tokens": tokens, "pages": []} for i in range(n)]}


def test_search_fills_the_budget_past_five_bundles():
    d = doc(9, 300)
    hits = search.assemble([(d, i, 1 - i / 10) for i in range(9)])
    assert [h["id"] for h in hits] == [0, 1, 2, 3, 4, 5]                  # 300 × 6 = 1,800 — 일곱째는 2,100 이라 건너뜀
    assert sum(h["tokens"] for h in hits) <= search.BUDGET
    assert len(search.assemble([(d, i, 1 - i / 10) for i in range(9)], k=2)) == 2   # 수를 주면 그 수까지(표 검색 · 비교 도구)
