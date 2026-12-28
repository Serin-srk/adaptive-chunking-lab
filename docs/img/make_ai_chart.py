"""README 「AI 쓰기」 칸 차트(영어 · 한국어) — AI 끔 vs 켬 읽기 정확도. 숫자는 개발 때 읽기 시험 기록 그대로:
수식 = T27(42개 중 완전히 맞음 · 끔 = T25 「지금 글」 7)
· 그림 = T34(28장 · 끔 = 설명 없음). 다시 만들기: uv run python docs/img/make_ai_chart.py"""
from make_chart import HERE, svg

ROWS = [(round(7 / 42 * 100, 1), round(40 / 42 * 100, 1)), (0.0, 100.0)]
TEXT = {"en": {"title": "AI on reads what free mode misses: formulas and pictures",
               "sub": "Reading accuracy: formulas read fully correctly · pictures described correctly",
               "rows": ("Formulas", "Pictures"),
               "sub_rows": ("42 from 8 PDFs", "28 pictures"),
               "series": ("AI on (Claude Haiku 5.5)", "AI off (free)"), "q": "{n}", "gain": "points gained", "zero": "none",
               "src": "Claude Haiku 5.5 — effort high for pictures, medium for formulas · reading tests, November 2026",
               "cond": "Small sets, tuned on this same material · reading, not search (the benchmark below was run with AI off)", "band": False},
        "ko": {"title": "AI 를 켜면 무료 방식이 놓치는 수식과 그림을 읽습니다",
               "sub": "읽기 정확도: 수식은 완전히 맞게 읽은 비율 · 그림은 설명이 맞은 비율",
               "rows": ("수식", "그림"),
               "sub_rows": ("PDF 8개의 42개", "28장"),
               "series": ("AI 켬 (Claude Haiku 5.5)", "AI 끔 (무료)"), "q": "{n}", "gain": "오른 폭", "zero": "없음",
               "src": "Claude Haiku 5.5 — 그림은 effort high, 수식은 medium · 읽기 시험 2026년 11월",
               "cond": "시험 규모가 작고 같은 자료로 방법을 다듬었습니다 · 검색이 아니라 읽기 정확도(아래 공개 비교는 AI 끔)", "band": False}}

if __name__ == "__main__":
    for lang, tx in TEXT.items():
        rows = [(n, on, off) for n, (off, on) in zip(tx["sub_rows"], ROWS)]
        (HERE / f"ai-effect{'' if lang == 'en' else '-ko'}.svg").write_text(svg(tx, rows), encoding="utf-8")
    print("docs/img/ai-effect.svg · ai-effect-ko.svg")
