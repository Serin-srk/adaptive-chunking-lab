"""표 검색 낱말 맞추기 — 낱말 · 숫자 다듬기 · 가까운 낱말 · 행 · 열 이름 점수(table_search.py 에서 나눔 · 2026-12-13 공개 전 검수 — 파일 300줄)
달 이름(영 · 서)은 숫자로 · 숫자 앞 0 뗌 · 「2015=100」 같은 기준 해 표기는 뺌"""
import re
import unicodedata

WORD = re.compile(r"[0-9]+(?:[.,][0-9]+)*|[^\W\d_]+", re.U)
BASE = re.compile(r"(?:19|20)\d{2}\s*=\s*100")
ABBR = re.compile(r"\b(?:[^\W\d_]\.){2,}(?:[^\W\d_]\b)?")  # 「I.V.A」 · 「I.R.P.F.」 → 한 낱말
CAMEL, GAP = re.compile(r"(?<=[a-z]{2})(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z]{2})"), re.compile(r"(?<![가-힣])([가-힣])\s+(?=[가-힣](?![가-힣]))")  # 「SpotPriceDKK」 → Spot Price DKK(kWh · GWh 는 그대로) · 「교   육」 → 교육(table-search-3)
SHORT = re.compile(r"[a-zà-ÿ]{1,2}")  # 점수에서 빼는 짧은 라틴 낱말(de · la · of · in)
MONTHS = {w: str(n) for n, names in enumerate((
    ("january", "jan", "enero", "ene"), ("february", "feb", "febrero"), ("march", "mar", "marzo"), ("april", "apr", "abril", "abr"),
    ("may", "mayo"), ("june", "jun", "junio"), ("july", "jul", "julio"), ("august", "aug", "agosto", "ago"),
    ("september", "sep", "sept", "septiembre"), ("october", "oct", "octubre"), ("november", "nov", "noviembre"),
    ("december", "dec", "diciembre", "dic")), 1) for w in names}


def words(s: str) -> set[str]:
    """낱말 · 숫자(쉼표 · 「년 · 월 · 일」 떼고 · 앞 0 떼고 · 달 이름은 숫자로) — 「2026년 10월」 ↔ 「2026 10」 · 「March 2024」 ↔ 「2024-03」"""
    out = set()
    s = ABBR.sub(lambda m: m.group(0).replace(".", ""), BASE.sub(" ", GAP.sub(r"\1", CAMEL.sub(" ", unicodedata.normalize("NFC", s))).lower()))
    for tok in WORD.findall(s):
        for w in tok.split(".") if re.fullmatch(r"\d{1,4}(?:\.\d{1,4}){2}", tok) else [tok]:  # 「31.12.2025」 같은 날짜는 나눔(소수 · 「2.2」 는 그대로)
            w = re.sub(r"(?<=\d)(년|월|일)$", "", w.replace(",", ""))
            out.add(MONTHS.get(w) or (w.lstrip("0") or "0" if w.isdigit() else w))
    return {w for w in out if w}


def close(a: str, b: str) -> bool:
    """앞부분이 같은 낱말(복수 · 조사 · 어미 3글자 이내 — 「presupuesto」 ↔ 「presupuestos」 · 「근로소득」 ↔ 「근로소득은」)"""
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 3 and not short.isdigit() and long_.startswith(short) and len(long_) - len(short) <= 3


def score(q: set[str], flat: str, name: str) -> int:
    """행 · 열 이름의 낱말 중 질문에 맞는 수 — 같은 낱말 · 가까운 낱말 · 질문 글 안에 든 낱말(「취업자는」 안 「취업자」) · 짧은 라틴 낱말은 안 셈"""
    return sum(1 for w in words(name) if not SHORT.fullmatch(w) and (w in q or (not w.isdigit() and (len(w) >= 2 and w in flat or any(close(w, x) for x in q)))))
