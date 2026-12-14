"""README 맨 위 차트(영어 · 한국어)를 다시 만든다 — 숫자는 공개 비교 v1(내부 기록 「채점 v1」) 그대로. 다시 만들기: uv run python docs/img/make_chart.py"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = [(341, 76.2, 72.4), (40, 85.0, 72.5), (102, 63.7, 57.8), (98, 94.9, 89.8), (92, 95.7, 93.5), (107, 68.2, 68.2)]  # 첫 줄 = 영어 전체(요약)
TEXT = {"en": {"title": "Ahead of fixed-size chunking on 5 of 6 document sets, tied on the 6th",
               "sub": "Share of questions whose full evidence landed in the retrieved chunks · 2,000-token budget · same embedding and search",
               "rows": ("English, overall", "Wikipedia tables", "Research papers", "Korean documents", "Financial reports", "Wikipedia text"),
               "series": ("Adaptive Chunking Lab (adaptive)", "Fixed 256-token chunks"), "q": "{n} questions", "gain": "points ahead",
               "src": "Public benchmark: UDA (English) and Allganize RAG-Evaluation-Dataset-KO (Korean)",
               "cond": "Free mode: AI off · BGE-M3 embedding on your own computer · no re-ranker · no paid API"},
        "ko": {"title": "6개 묶음 중 5개에서 고정 크기 청킹보다 높고, 1개는 같습니다",
               "sub": "검색된 청크 안에 답의 근거가 모두 들어온 질문 비율 · 2,000토큰 예산 · 두 방식 모두 같은 임베딩 · 같은 검색",
               "rows": ("영어 전체", "위키 표", "논문", "한국어 문서", "재무 보고서", "위키 글"),
               "series": ("Adaptive Chunking Lab (적응형)", "고정 256토큰"), "q": "질문 {n}개", "gain": "앞선 폭",
               "src": "공개 자료: UDA(영어) · Allganize RAG-Evaluation-Dataset-KO(한국어)",
               "cond": "무료 방식: AI 끔 · 내 컴퓨터에서 도는 BGE-M3 임베딩 · 재정렬 없음 · 유료 API 없음"}}
# 색: 사용자 디자인(다크 네이비 + 베이비핑크 그라데이션 · viewer/style.css :root 토큰 그대로) — 우리 막대 = 네이비 → 분홍 그라데이션,
# 상대 막대 = 흐린 네이비(물러나게) · 값은 막대마다 글자로(색만으로 읽지 않게)
C = {"ink": "#e9ecf8", "muted": "#9aa5c8", "faint": "#7d88ad", "grid": "rgba(154,165,200,0.12)", "edge": "rgba(249,188,211,0.35)",
     "base": "#46558a", "pill": "rgba(249,188,211,0.16)", "pill_ink": "#ffd6e5", "even": "rgba(154,165,200,0.14)",
     "band": "rgba(249,188,211,0.07)", "navy950": "#070d1f", "navy900": "#0b1430", "navy800": "#12204a", "navy600": "#2b4080",
     "pink300": "#f9bcd3", "pink400": "#f39ab9"}
W, PAD, X0, X1, BADGE = 880, 32, 236, 700, 772
HEAD, ROW, BAR, GAP = 150, 54, 14, 3
FONT = "Pretendard, -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', 'Segoe UI', 'Noto Sans KR', sans-serif"


def bar(x: float, y: float, w: float, color: str) -> str:
    """기준선 쪽은 각지고 값 끝만 둥근 막대"""
    r = min(BAR / 2, w / 2)
    return (f'<path d="M{x},{y} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} v{BAR - 2 * r} a{r},{r} 0 0 1 -{r},{r} h-{w - r:.1f} z" '
            f'fill="{color}"/>')


def text(x, y, s, size=13, color=C["muted"], weight=400, anchor="start") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{s}</text>'


DEFS = ('<defs>'  # 카드 바탕 · 빛 · 우리 막대 · 범례 색 — 모든 차트 같음
        f'<linearGradient id="card" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{C["navy800"]}"/>'
        f'<stop offset="0.6" stop-color="{C["navy900"]}"/><stop offset="1" stop-color="{C["navy950"]}"/></linearGradient>'
        f'<radialGradient id="glow" cx="0.92" cy="0.05" r="0.6"><stop offset="0" stop-color="{C["pink300"]}" stop-opacity="0.16"/>'
        f'<stop offset="1" stop-color="{C["pink300"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="ours" gradientUnits="userSpaceOnUse" x1="{X0}" y1="0" x2="{X1}" y2="0">'
        f'<stop offset="0" stop-color="{C["navy600"]}"/><stop offset="0.55" stop-color="{C["pink400"]}"/>'
        f'<stop offset="1" stop-color="{C["pink300"]}"/></linearGradient>'
        f'<linearGradient id="swatch"><stop offset="0" stop-color="{C["pink400"]}"/><stop offset="1" stop-color="{C["pink300"]}"/></linearGradient></defs>')


def svg(tx: dict, rows=ROWS) -> str:
    """rows = (부제 값, 우리 값, 견줄 값) · tx 에 band False 면 첫 줄 바탕 없음 · zero 가 있으면 0 막대 이름표"""
    sx = lambda v: X0 + (X1 - X0) * v / 100  # noqa: E731
    bottom = HEAD + ROW * len(rows) - 8
    h = bottom + 92
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" font-family="{FONT}" '
           f'role="img" aria-label="{tx["title"]}">', DEFS,
           f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="16" fill="url(#card)" stroke="{C["edge"]}"/>',
           f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="16" fill="url(#glow)"/>',
           text(PAD, 46, tx["title"], 21, C["ink"], 700), text(PAD, 72, tx["sub"], 13)]
    x = PAD  # 범례 — 제목 바로 아래 한 줄
    for name, color in zip(tx["series"], ("url(#swatch)", C["base"])):
        out += [f'<rect x="{x}" y="96" width="12" height="12" rx="3" fill="{color}"/>', text(x + 20, 107, name, 13, C["ink"], 500)]
        x += 20 + len(name) * 7.6 + 28
    out.append(text(BADGE + 38, 107, tx["gain"], 12, C["faint"], 500, "middle"))  # 오른쪽 알약 칸 머리
    if tx.get("band", True):
        out.append(f'<rect x="{PAD - 12}" y="{HEAD - 14}" width="{W - 2 * PAD + 24}" height="{ROW - 4}" rx="8" fill="{C["band"]}"/>')  # 요약 줄 바탕
    for v in (0, 25, 50, 75, 100):  # 세로 격자 — 아주 옅게
        out += [f'<line x1="{sx(v)}" y1="{HEAD - 14}" x2="{sx(v)}" y2="{bottom}" stroke="{C["grid"]}"/>',
                text(sx(v), bottom + 20, f"{v}%", 12, C["faint"], anchor="middle")]
    first = 700 if tx.get("band", True) else 600
    for r, (name, (n, ours, fixed)) in enumerate(zip(tx["rows"], rows)):
        y = HEAD + r * ROW
        out += [text(PAD, y + 12, name, 15, C["ink"], first if r == 0 else 600), text(PAD, y + 30, tx["q"].format(n=n), 12, C["faint"])]
        for k, (v, color) in enumerate(((ours, "url(#ours)"), (fixed, C["base"]))):
            by = y + k * (BAR + GAP)
            out += [bar(X0, by, sx(v) - X0, color),
                    text(sx(v) + 7, by + 11.5, tx["zero"] if v == 0 and "zero" in tx else f"{v:.1f}", 12.5, C["ink"] if k == 0 else C["muted"], 600 if k == 0 else 400)]
        d = ours - fixed
        label, fill, ink = (f"+{d:.1f}", C["pill"], C["pill_ink"]) if d > 0 else ("±0.0", C["even"], C["muted"])
        out += [f'<rect x="{BADGE}" y="{y + 1}" width="76" height="28" rx="14" fill="{fill}"/>',
                text(BADGE + 38, y + 20, label, 15, ink, 700, "middle")]
    out += [text(PAD, h - 40, tx["src"], 12, C["faint"]), text(PAD, h - 20, tx["cond"], 12, C["muted"], 600)]
    return "\n".join(out + ["</svg>"]) + "\n"


if __name__ == "__main__":
    for lang, tx in TEXT.items():
        (HERE / f"benchmark{'' if lang == 'en' else '-ko'}.svg").write_text(svg(tx), encoding="utf-8")
    print("docs/img/benchmark.svg · benchmark-ko.svg")
