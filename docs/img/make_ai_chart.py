"""README 「AI 쓰기」 칸 차트(영어 · 한국어) — AI 끔 vs 켬 읽기 정확도. 숫자는 개발 때 읽기 시험 기록 그대로:
스캔 = 「순서 무시」 글자 일치(T45) · 수식 = T27(42개 중 완전히 맞음 · 끔 = T25 「지금 글」 7)
· 그림 = T34(28장 · 끔 = 설명 없음). 다시 만들기: uv run python docs/img/make_ai_chart.py"""
from make_chart import HERE, svg

ROWS = [(78.2, 96.4), (95.5, 98.9), (92.1, 97.7), (round(7 / 42 * 100, 1), round(40 / 42 * 100, 1)), (0.0, 100.0)]
TEXT = {"en": {"title": "AI on fixes what OCR misses: Korean scans, formulas, pictures",
               "sub": "Reading accuracy: characters read correctly on scans · formulas read fully correctly · pictures described correctly",
               "rows": ("Korean scanned pages", "English scanned pages", "Degraded scans", "Formulas", "Pictures"),
               "sub_rows": ("6 clean pages", "5 clean pages", "11 pages, Korean and English", "42 from 8 PDFs", "28 pictures"),
               "series": ("AI on (Claude Haiku 5.5)", "AI off (free)"), "q": "{n}", "gain": "points gained", "zero": "none",
               "src": "Claude Haiku 5.5 — effort high for scans and pictures, medium for formulas · reading tests, November 2026",
               "cond": "Small sets, tuned on these same pages · reading, not search (the benchmark below was run with AI off)", "band": False},
        "ko": {"title": "AI 를 켜면 OCR 이 놓친 부분을 고칩니다 — 특히 한국어 스캔 · 수식 · 그림",
               "sub": "읽기 정확도: 스캔은 맞게 읽은 글자 비율 · 수식은 완전히 맞게 읽은 비율 · 그림은 설명이 맞은 비율",
               "rows": ("한국어 스캔 페이지", "영어 스캔 페이지", "상태 나쁜 스캔", "수식", "그림"),
               "sub_rows": ("깨끗한 6쪽", "깨끗한 5쪽", "11쪽 · 한국어와 영어", "PDF 8개의 42개", "28장"),
               "series": ("AI 켬 (Claude Haiku 5.5)", "AI 끔 (무료)"), "q": "{n}", "gain": "오른 폭", "zero": "없음",
               "src": "Claude Haiku 5.5 — 스캔 · 그림은 effort high, 수식은 medium · 읽기 시험 2026년 11월",
               "cond": "시험 규모가 작고 같은 페이지로 방법을 다듬었습니다 · 검색이 아니라 읽기 정확도(아래 공개 비교는 AI 끔)", "band": False}}

if __name__ == "__main__":
    for lang, tx in TEXT.items():
        rows = [(n, on, off) for n, (off, on) in zip(tx["sub_rows"], ROWS)]
        (HERE / f"ai-effect{'' if lang == 'en' else '-ko'}.svg").write_text(svg(tx, rows), encoding="utf-8")
    print("docs/img/ai-effect.svg · ai-effect-ko.svg")
