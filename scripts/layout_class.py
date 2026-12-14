"""문서 생김새 4칸 분류 — 조항식(clause) · 표 위주(table) · 슬라이드·짧은 조각(slides) · 일반 글(prose).

언어마다 단어를 넣지 않는다(내부 기록 2026-11-25 「정정 — 언어별 단어 대신 언어 무관 판단」):
- 번호 모양: 1. · 1.1 · 1) · (a) · (iv) · a) · Ⅳ · ① · § 3 · 「낱말 + 번호」(제1조 · Article 1 · Section 3.01 — 낱말이 무엇이든)
- Docling 구조: 표 안 글 몫 · 쪽당 글 양 · 번호 모양으로 시작하는 글 덩어리 몫
입력은 DoclingDocument 하나 — 형식(PDF·워드·HTML…)을 따지지 않는다. 문턱은 탐색 17개로 정하고 스페인어를 보기 전에 묶었다.
"""
import re
from statistics import median

from docling_core.types.doc import DocItemLabel, ListItem, TableItem

from metrics import item_text
from source_map import is_heading, source_text

_SHAPES = re.compile(
    r"\(?\d{1,3}(?:\.\d{1,3})*[.)]?(?=\s|$)"  # 1. · 1.1 · 1) · (1 · 12
    r"|\(\w{1,4}\)"                           # (a) · (iv) · (가)
    r"|\w[.)](?=\s)"                          # a) · A. · 가.
    r"|[IVXLC]{1,6}\.(?=\s)"                  # IV.
    r"|[Ⅰ-ⅿ①-⑳]"          # Ⅳ · ①
    r"|§\s*\d")
# 낱말 + 번호: 붙여 쓰면 뒤에 글자 2개까지(제1조 · 第1条), 띄어 쓰면 번호에서 끝(Article 1) — 「최대 15분」 은 안 셈
# 「Art. 1º」 처럼 줄임점 · 서수 표시(º ª °)도 — 2026-12-01 브라질 법(F59)
_WORD_NUMBER = re.compile(r"([^\W\d_]{1,12})(?:\d{1,3}(?:\.\d{1,3})*(?!\d)[^\W\d_]{0,2}|\.?\s\d{1,3}(?:\.\d{1,3})*[º°ª]?(?![\d\w]))")
_AFTER = ".:)(-\u2013\u2014"  # 낱말 + 번호 뒤에 올 수 있는 것 — 쉼표(August 30, 2024)는 안 됨
BLOCK_LABELS = {DocItemLabel.TITLE, DocItemLabel.SECTION_HEADER, DocItemLabel.TEXT, DocItemLabel.LIST_ITEM,
                DocItemLabel.PARAGRAPH}  # 캡션 · 각주 · 수식 · 코드는 번호 몫 분모에서 뺌

# 문턱 — 탐색 17개 특징만 보고 정함(plan.md 「문턱」 · 스페인어를 보기 전에 커밋). 값이 문턱 ± BAND 안이면 「애매」 → 디시젼에 물음
# 표 위주 = 표 안 숫자 글자 / 전체 글자(2026-12-01 · 개발 45개(V-R + V-R2)로 정함 — 표 몫 0.6 은 통계 보고서(표 몫 0.18~0.48)를 놓치고
# 글로 된 서식 표(R16b 0.67)를 표 위주로 봤음). 표 위주 0.028(R2A4)~0.53 / 그 밖 대부분 0.025 이하 · 수치 많은 보고서 R22 0.10 · R2C1 0.13
NUM_TABLE = 0.04
# 슬라이드 = 가로 쪽 몫(2026-12-01 · 옛 「쪽당 글자 ≤ 300」은 노션 PDF(222 ~ 334자)를 슬라이드로 · 글 많은 PDF 발표 자료(947자)를 놓침).
# 개발 73개: 슬라이드 11개 0.96 ~ 1.0 / 그 밖 PDF 0 ~ 0.06 → 가운데 0.5. 가로로 찍은 표 보고서 · 세로 슬라이드는 아직 못 봄(analysis.md)
LANDSCAPE = 0.5
QUOTES = "“\"«「'‘"  # 「“용어” means …」 처럼 따옴표 낱말로 시작하는 정의 조항도 조 단위(언어 무관 · H17)
# 번호 붙은 각주 · 참고문헌(「12. ^ Smith, J., 2019, …」)은 조 단위가 아님 — 주소 · doi 가 있거나 앞 150자에 해 + 쉼표 3개 이상(위키 PDF F71 ~ F74)
_URL = re.compile(r"https?://|www\.|doi[:.]", re.I)
_YEAR = re.compile(r"(?<!\d)(1[89]|20)\d\d(?!\d)")
NUMBERED_PARA = 0.4      # 조항식 ①: 긴 덩어리 중 번호로 시작하는 몫 — 조항식 0.58~0.92 / 일반 글 최대 0.20(애매한 viking 0.47)
WORD_NUMBER = 0.08       # 조항식 ②: 「낱말 + 번호」 머리 몫 — 조항식 0.10~0.50(조항식 일부는 0) / 일반 글 최대 0.045
NUMBERED_HEADING = 0.5  # 비교용(기획 원안 「제목이 번호 모양으로 시작」) — 17개에서 0.05~0.95 를 훑어 가장 많이 맞은 값(11/17 · 0.45·0.95 도 같음)
# 번호 제목 + 짧은 본문(「3. Exceptions」 + 한 문단): 계약서·라이선스와 번호 제목 단 보고서가 숫자로는 같은 모양이라(T18 · 93개)
# 규칙은 「확실한 일반 글」이라 하지 않고 애매로 넘겨 디시젼에 묻는다(내부 기록 2026-11-26 조항식 기준 ②)
SHORT_SECTION_SHARE = 0.6   # 번호 제목 몫 — MPL 0.9 · Common Paper 0.71 / 번호 제목 단 보고서 0.82~0.94
SHORT_SECTION_CHARS = 600   # 번호 제목 밑 본문 글자 중앙값 — MPL 353 · Common Paper 453 / 논문·RFC 973~1462
# 짧은 문서는 분류하지 않고 기본값 — 기본 청크 256 × 4. 이보다 짧으면 어떤 방식으로 잘라도 청크 몇 개라 차이가 작음
# 서식(빈칸 채우는 신청서)이 4칸에 안 맞아 자주 틀리는데 대부분 짧음(내부 기록 2026-11-26 · 사용자 「서식은 그럼 저렇게 해」)
SHORT_TOKENS = 1024
SHORT_SAMPLE = 8000  # 앞 8,000자만 먼저 셈 — 그래도 1,024 이하면 전체를 셈
PARA_CHARS = 60          # 「긴 덩어리」 = 이 글자 수 이상(제목·짧은 목록을 빼려고)
BAND = 0.25  # 2026-12-01 0.15 로 좁혔다 되돌림 — 폭만 좁혀 「애매」를 줄이는 것은 성능 개선이 아님(사용자 · analysis.md 0절)


def number_shape(text: str) -> bool:
    """글 덩어리 첫머리가 번호 모양인가 — 어느 언어든 같은 규칙"""
    t = text.lstrip()
    if not any(ch.isalpha() for ch in t):  # 「83」 같은 쪽 번호 · 숫자만 있는 덩어리
        return False
    if _SHAPES.match(t):
        return True
    m = _WORD_NUMBER.match(t)
    if not m or m.group(1)[0].islower():  # 「and 3 more」 같은 문장 속 숫자는 뺌
        return False
    rest = t[m.end():]
    if not rest.strip() or rest[0] in _AFTER:
        return True
    return rest[0].isspace() and not rest.lstrip()[0].islower() and rest.lstrip()[0] != ","  # 「Table 3 shows」 는 뺌


def reference(text: str) -> bool:
    return bool(_URL.search(text)) or (bool(_YEAR.search(text[:150])) and text[:150].count(",") >= 3)


def clause_unit(text: str) -> bool:
    """조 단위 덩어리 — 번호 모양으로 시작하거나 따옴표 낱말(정의 조항)로 시작 · 각주 · 참고문헌은 뺌"""
    return (number_shape(text) or text.lstrip()[:1] in QUOTES) and not reference(text)


def number_only(text: str) -> bool:
    """덩어리가 번호뿐인가 — 「Artículo 38.」 · 「SECTION 7.03.」 · 「(h)」 · 「1.」. 숫자만(「12」 쪽 번호)은 아님"""
    t = text.strip()
    if not t or len(t) > 20 or t.isdigit():
        return False
    m = _SHAPES.match(t + " ") or _WORD_NUMBER.match(t)  # 「IV.」 처럼 끝에 빈칸이 없어도
    return bool(m) and not t[m.end():].strip(" " + _AFTER)


def join_numbers(texts: list[str]) -> list[str]:
    """번호뿐인 덩어리를 바로 뒤 덩어리 머리에 붙인다 — Docling 이 HTML 의 조항 번호를 따로 내서(T15 · T16 · BACKLOG).
    형식은 따지지 않는다. 붙인 뒤 「Section 6.4 , Seller…」 처럼 문장 속 참조면 number_shape 가 걸러 낸다"""
    out, i = [], 0
    while i < len(texts):
        t = last = texts[i]
        i += 1
        while number_only(last) and i < len(texts):  # 「TÍTULO I」 「Artículo 1.」 처럼 번호가 겹쳐도 본문까지
            last = texts[i]
            t, i = f"{t.strip()} {last.lstrip()}", i + 1
        out.append(t)
    return out


def block_text(item) -> str:
    """목록 항목은 Docling 이 번호(marker)를 떼어 두므로 다시 붙여 본다"""
    text = getattr(item, "text", "") or ""
    if isinstance(item, ListItem) and item.enumerated and item.marker:
        return f"{item.marker} {text}"
    return text


def section_chars(spans) -> float | None:
    """번호로 시작하는 제목마다 그 밑(다음 제목 전까지) 본문 글자 수의 중앙값 — 번호 제목이 없으면 None"""
    bodies, cur = [], None
    for _, _, it in spans:
        if not isinstance(it, TableItem) and it.label not in BLOCK_LABELS:
            continue
        if not isinstance(it, TableItem) and is_heading(it):
            if cur is not None:
                bodies.append(cur)
            cur = 0 if number_shape(block_text(it)) else None
        elif cur is not None:
            cur += len(item_text(it))
    if cur is not None:
        bodies.append(cur)
    return float(median(bodies)) if bodies else None


def count_tokens(text: str, tokenizer) -> int:
    n = tokenizer.count_tokens(text[:SHORT_SAMPLE])
    return tokenizer.count_tokens(text) if n <= SHORT_TOKENS and len(text) > SHORT_SAMPLE else n


def features(doc, tokenizer=None) -> dict:
    """tokenizer 를 주면 「tokens」(짧은 문서 판단용)도 잰다 — 없으면 None(짧은 문서 판단을 안 함)"""
    text, spans = source_text(doc)[:2]
    total = sum(len(item_text(it)) for _, _, it in spans)
    table = sum(len(item_text(it)) for _, _, it in spans if isinstance(it, TableItem))
    table_digits = sum(sum(c.isdigit() for c in item_text(it)) for _, _, it in spans if isinstance(it, TableItem))
    items = [it for _, _, it in spans if not isinstance(it, TableItem) and it.label in BLOCK_LABELS]
    texts = join_numbers([block_text(it) for it in items])
    heads = [block_text(it) for it in items if is_heading(it)]
    numbered = [t for t in texts if number_shape(t)]
    long_ = [t for t in texts if len(t) >= PARA_CHARS]
    pages = len(doc.pages)
    sizes = [p.size for p in doc.pages.values() if p.size]
    share = lambda part, whole: round(len(part) / len(whole), 3) if whole else 0.0  # noqa: E731
    return {"chars": total, "pages": pages, "blocks": len(texts),
            "table_share": round(table / total, 3) if total else 0.0,
            "num_table": round(table_digits / total, 3) if total else 0.0,
            "slide_format": "presentationml" in (doc.origin.mimetype if doc.origin else ""),  # PPT 는 쪽당 글자가 많아도 슬라이드
            "chars_per_page": round(total / pages) if pages else None,
            "landscape": round(sum(s.width > s.height for s in sizes) / len(sizes), 3) if sizes else None,
            "numbered_para": share([t for t in long_ if clause_unit(t)], long_),
            "word_number": share([t for t in numbered if _WORD_NUMBER.match(t.lstrip())], texts),
            "numbered_heading": share([t for t in heads if number_shape(t)], heads),
            "section_chars": section_chars(spans),
            "tokens": count_tokens(text, tokenizer) if tokenizer else None}


def near(value: float, cut: float) -> bool:
    return abs(value - cut) <= BAND * cut


def classify(f: dict, heading: bool = False) -> tuple[str, bool]:
    """(칸, 확실한가). 짧은 문서(SHORT_TOKENS 이하)는 「default」 — 칸을 고르지 않음. 순서: PPT 면 슬라이드 → 가로 쪽이 많으면 슬라이드(표 안 숫자도 많으면 단서가 부딪혀 애매) → 표 위주(표 안 숫자 몫) → 조항식(① 또는 ②) → 일반 글. 글이 없으면 일반 글·애매.
    번호 제목 + 짧은 본문(SHORT_SECTION_*)이면 일반 글이어도 애매 — 디시젼에 묻는다.
    heading=True 면 조항식을 기획 원안대로 「번호로 시작하는 제목 몫」 하나로만 본다(비교용)"""
    if f.get("tokens") is not None and f["tokens"] <= SHORT_TOKENS:
        return "default", True  # 분류하지 않음 — 기본값으로 자름
    if not f["chars"]:
        return "prose", False
    if f["slide_format"]:
        return "slides", True
    if (f["landscape"] or 0) >= LANDSCAPE:
        return "slides", f["num_table"] < NUM_TABLE  # 가로 통계표일 수도 있음 — 표 안 숫자가 많으면 애매
    if f["num_table"] >= NUM_TABLE:
        return "table", not near(f["num_table"], NUM_TABLE)
    sure = not near(f["num_table"], NUM_TABLE)
    signals = [(f["numbered_heading"], NUMBERED_HEADING)] if heading else \
        [(f["numbered_para"], NUMBERED_PARA), (f["word_number"], WORD_NUMBER)]
    hits = [(v, cut) for v, cut in signals if v >= cut]
    if hits:
        return "clause", sure and any(not near(v, cut) for v, cut in hits)
    short = f.get("section_chars")
    short_sections = f["numbered_heading"] >= SHORT_SECTION_SHARE and short is not None and short <= SHORT_SECTION_CHARS
    return "prose", sure and not short_sections and not any(near(v, cut) for v, cut in signals)
