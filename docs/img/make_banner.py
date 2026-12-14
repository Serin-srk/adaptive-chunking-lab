"""README 맨 위 배너(영어 · 한국어)를 만든다 — 움직임: 원본 덩어리가 하나씩 청크가 됨 → 돋보기가 훑다 표 청크에서 멈추고 빛남.
움직임 줄이기를 켠 사람에게는 마지막 장면만. CSS 가 안 도는 곳에서도 마지막 장면(모두 보임)이 남게, 숨김은 keyframes 안에서만.
다시 만들기: uv run python docs/img/make_banner.py"""
import sys
import xml.dom.minidom
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "Serin Kim"   # 사용자 「내 이름 들어가는 게 좋아」 · 배너에도(2026-12-13) — 깃허브 프로필 표시 이름
FONT = "Pretendard, -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', 'Segoe UI', 'Noto Sans KR', sans-serif"
TEXT = {"en": {"eyebrow": "BUILT ON DOCLING · RAG CHUNKING + RETRIEVAL", "l1": "Chunks every document the way it is built,",
               "l2": "then finds the evidence for your answer.", "pills": ("PDF", "Word", "PPT", "Excel", "HTML", "Scan"),
               "cap": "Sends only the match", "label": "Adaptive Chunking Lab: chunks each document by its structure, then retrieves the evidence"},
        "ko": {"eyebrow": "DOCLING 기반 · RAG 청킹 + 검색", "l1": "문서 구조에 맞게 자르고,", "l2": "답의 근거까지 찾아 줍니다.",
               "pills": ("PDF", "Word", "PPT", "Excel", "HTML", "스캔"), "cap": "찾은 청크만 넘김",
               "label": "Adaptive Chunking Lab: 문서 구조에 맞게 자르고, 답의 근거까지 찾아 줍니다"}}
# 덩어리 색 = 결과 화면 viewer/style.css 의 덩어리 종류 색 · 위에서 아래로 제목 · 글 · 표 · 목록 · 그림
KINDS = ("#c3c9e4", "#8fb3ff", "#4fd1a5", "#a3e635", "#b794f6")
BLOCKS = ((543, 54, 76, 17), (543, 74, 104, 38), (543, 115, 104, 46), (543, 165, 88, 38), (543, 205, 66, 42))  # 원본 쪽 덩어리 둘레(반짝임)
HIT = 2          # 검색에 걸리는 청크 = 표
LOOP = 7.0       # 초
CHUNK_AT = [0.4 + i * 0.45 for i in range(5)]   # 청크가 들어오는 때
SCAN = (3.0, 3.5, 4.0)                           # 돋보기가 청크 0 · 1 · 2 에 닿는 때
GLOW, OUT, END = 4.1, 6.3, 6.8                   # 빛남 시작 · 사라짐 시작 · 끝


def pct(t: float) -> str:
    return f"{t / LOOP * 100:.1f}%"


def style() -> str:
    k = []
    for i, t in enumerate(CHUNK_AT):
        k.append(f"@keyframes c{i}{{0%,{pct(t)}{{opacity:0;transform:translateX(-26px)}}{pct(t + .4)},{pct(OUT)}{{opacity:1;transform:none}}"
                 f"{pct(END)},100%{{opacity:0;transform:none}}}}.c{i}{{animation:c{i} {LOOP}s infinite}}")
        k.append(f"@keyframes f{i}{{0%,{pct(t - .1)}{{opacity:0}}{pct(t + .1)}{{opacity:1}}{pct(t + .6)},100%{{opacity:0}}}}.f{i}{{animation:f{i} {LOOP}s infinite}}")
    a, b, c = SCAN
    k.append(f"@keyframes mag{{0%,{pct(a - .3)}{{opacity:0;transform:translateY(-84px)}}{pct(a)}{{opacity:1;transform:translateY(-84px)}}{pct(b)}{{transform:translateY(-42px)}}"
             f"{pct(c)},{pct(OUT)}{{opacity:1;transform:none}}{pct(END)},100%{{opacity:0;transform:none}}}}.mag{{animation:mag {LOOP}s infinite}}")
    k.append(f"@keyframes hit{{0%,{pct(GLOW)}{{opacity:0}}{pct(GLOW + .3)},{pct(OUT)}{{opacity:1}}{pct(END)},100%{{opacity:0}}}}.hit{{animation:hit {LOOP}s infinite}}")
    k.append("@media (prefers-reduced-motion: reduce){.c0,.c1,.c2,.c3,.c4,.mag,.hit,.f0,.f1,.f2,.f3,.f4{animation:none}}")
    return "".join(k)


def pills(words: tuple) -> str:
    out, x = [], 40
    for w in words:
        width = 24 + sum(14 if ord(ch) > 0x3000 else 9.5 for ch in w)
        out.append(f'<rect x="{x}" y="218" width="{width:.0f}" height="28" rx="14" fill="rgba(249,188,211,0.12)" stroke="rgba(249,188,211,0.35)"/>'
                   f'<text x="{x + width / 2:.1f}" y="237" text-anchor="middle">{w}</text>')
        x += width + 8
    return f'<g font-size="14" font-weight="600" fill="#ffd6e5">{"".join(out)}</g>'


def page() -> str:
    """원본 한 쪽 + 덩어리마다 반짝이는 테두리(처음엔 안 보임)"""
    g, t, l, f = KINDS[0], KINDS[1], KINDS[3], KINDS[4]
    body = (f'<rect x="530" y="40" width="130" height="220" rx="8" fill="#12204a" stroke="rgba(233,236,248,0.18)"/>'
            f'<rect x="546" y="58" width="70" height="9" rx="3" fill="{g}"/>'
            f'<g fill="{t}" opacity="0.85"><rect x="546" y="78" width="98" height="6" rx="3"/><rect x="546" y="90" width="90" height="6" rx="3"/><rect x="546" y="102" width="94" height="6" rx="3"/></g>'
            f'<rect x="546" y="118" width="98" height="40" rx="3" fill="rgba(79,209,165,0.15)" stroke="{KINDS[2]}"/>'
            f'<path d="M546 131.3H644M546 144.6H644M578.7 118V158M611.3 118V158" stroke="{KINDS[2]}" stroke-opacity="0.6"/>'
            f'<g fill="{l}"><circle cx="550" cy="172" r="2.5"/><circle cx="550" cy="184" r="2.5"/><circle cx="550" cy="196" r="2.5"/></g>'
            f'<g fill="{l}" opacity="0.7"><rect x="557" y="169" width="70" height="6" rx="3"/><rect x="557" y="181" width="58" height="6" rx="3"/><rect x="557" y="193" width="66" height="6" rx="3"/></g>'
            f'<rect x="546" y="208" width="60" height="36" rx="4" fill="rgba(183,148,246,0.25)" stroke="{f}"/>'
            f'<polyline points="550,240 566,222 577,233 586,226 602,240" fill="none" stroke="{f}" stroke-width="2" stroke-linejoin="round"/>')
    flash = "".join(f'<rect class="f{i}" opacity="0" x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="rgba(249,188,211,0.12)" stroke="#f9bcd3" stroke-width="2"/>'
                    for i, (x, y, w, h) in enumerate(BLOCKS))
    return body + flash


def chunks() -> str:
    out = []
    for i, color in enumerate(KINDS):
        y = 52 + i * 42
        out.append(f'<g class="c{i}"><rect x="714" y="{y}" width="136" height="34" rx="8" fill="#1c2e63" stroke="rgba(233,236,248,0.12)"/>'
                   f'<rect x="714" y="{y}" width="5" height="34" rx="2" fill="{color}"/>'
                   f'<rect x="728" y="{y + 11}" width="90" height="5" rx="2.5" fill="rgba(233,236,248,0.35)"/><rect x="728" y="{y + 21}" width="64" height="5" rx="2.5" fill="rgba(233,236,248,0.2)"/></g>')
    y = 52 + HIT * 42
    out.append(f'<g class="hit"><rect x="710" y="{y - 4}" width="144" height="42" rx="11" fill="none" stroke="rgba(243,154,185,0.35)" stroke-width="6"/>'
               f'<rect x="714" y="{y}" width="136" height="34" rx="8" fill="rgba(243,154,185,0.32)" stroke="#f9bcd3" stroke-width="1.5"/>'
               f'<rect x="714" y="{y}" width="5" height="34" rx="2" fill="{KINDS[HIT]}"/>'
               f'<rect x="728" y="{y + 11}" width="90" height="5" rx="2.5" fill="rgba(255,214,229,0.85)"/><rect x="728" y="{y + 21}" width="64" height="5" rx="2.5" fill="rgba(255,214,229,0.55)"/></g>')
    return "".join(out)


def svg(lang: str) -> str:
    s = TEXT[lang]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="300" viewBox="0 0 880 300" font-family="{FONT}" role="img" aria-label="{s['label']} — by {NAME}">
<style>{style()}</style>
<defs><linearGradient id="card" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#12204a"/><stop offset="0.6" stop-color="#0b1430"/><stop offset="1" stop-color="#070d1f"/></linearGradient>
<radialGradient id="glow" cx="0.85" cy="0.1" r="0.7"><stop offset="0" stop-color="#f9bcd3" stop-opacity="0.20"/><stop offset="1" stop-color="#f9bcd3" stop-opacity="0"/></radialGradient>
<linearGradient id="title" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#e9ecf8"/><stop offset="0.55" stop-color="#ffd6e5"/><stop offset="1" stop-color="#f39ab9"/></linearGradient>
<linearGradient id="arrow" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2b4080"/><stop offset="1" stop-color="#f9bcd3"/></linearGradient></defs>
<rect x="0.5" y="0.5" width="879" height="299" rx="16" fill="url(#card)" stroke="rgba(249,188,211,0.35)"/>
<rect x="0.5" y="0.5" width="879" height="299" rx="16" fill="url(#glow)"/>
<text x="40" y="70" font-size="15" font-weight="600" letter-spacing="1.5" fill="#f9bcd3">{s['eyebrow']}</text>
<text x="40" y="118" font-size="38" font-weight="800" fill="url(#title)">Adaptive Chunking Lab</text>
<text x="40" y="160" font-size="20" fill="#e9ecf8">{s['l1']}</text>
<text x="40" y="188" font-size="20" fill="#9aa5c8">{s['l2']}</text>
{pills(s['pills'])}
{page()}
<path d="M672 150H702" stroke="url(#arrow)" stroke-width="3" stroke-linecap="round"/>
<polyline points="695,143 703,150 695,157" fill="none" stroke="#f9bcd3" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
{chunks()}
<g class="mag"><circle cx="834" cy="153" r="8" fill="#0b1430" stroke="#ffd6e5" stroke-width="2.5"/><path d="M840 159L846 165" stroke="#ffd6e5" stroke-width="3" stroke-linecap="round"/></g>
<text x="40" y="280" font-size="15" font-weight="600" fill="#c3c9e4">by {NAME}</text>
<text class="hit" x="782" y="278" font-size="13" fill="#9aa5c8" text-anchor="middle">{s['cap']}</text>
</svg>
"""


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    for lang, name in (("en", "banner.svg"), ("ko", "banner-ko.svg")):
        text = svg(lang)
        xml.dom.minidom.parseString(text)  # 깨진 SVG 는 깃허브에서 그림 대신 이름만 보임 — 여기서 멈춤
        (out / name).write_text(text)
        print(out / name)


if __name__ == "__main__":
    main()
