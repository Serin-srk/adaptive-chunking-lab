"""청크·전략을 재는 순수 함수 — DoclingDocument 형식과 무관하게 같은 잣대로 잰다."""

import re
import statistics

from docling_core.types.doc import TableItem

# 문장 끝으로 보는 마지막 글자: 문장부호·닫는 괄호·따옴표·표 줄 끝, 한국어 종결(다/요/음/함/됨/임)
SENTENCE_END = re.compile(r"""[.?!。…)\]」』"'|다요음함됨임]$""")


def flags(tokens: int, max_tokens: int, headings: list, labels: list) -> list[str]:
    out = []
    if tokens > max_tokens:
        out.append("토큰 초과")
    if not headings:
        out.append("제목 없음")
    if "table" in labels:
        out.append("표")
    return out


def stats(tokens: list[int], max_tokens: int, bins: int = 8) -> dict:
    """한도 안쪽은 같은 폭 구간 bins 개, 한도를 넘는 것은 마지막 「초과」 구간 하나로 센다."""
    if not tokens:
        return {"count": 0, "min": None, "max": None, "mean": None, "over": 0, "total": 0, "histogram": []}
    width = max(1, -(-max_tokens // bins))  # 올림 나눗셈
    hist = [{"from": i * width, "to": min((i + 1) * width, max_tokens), "count": 0, "over": False}
            for i in range(bins)]
    hist.append({"from": max_tokens + 1, "to": None, "count": 0, "over": True})
    for t in tokens:
        hist[-1 if t > max_tokens else min(t // width, bins - 1)]["count"] += 1
    return {"count": len(tokens), "min": min(tokens), "max": max(tokens), "total": sum(tokens),
            "mean": round(statistics.mean(tokens), 1), "over": sum(t > max_tokens for t in tokens),
            "histogram": hist}


def chars(text: str | None) -> int:
    """공백을 뺀 글자 수 — PDF 글자층과 Docling 결과를 같은 기준으로 세려고."""
    return sum(not ch.isspace() for ch in text or "")


def content_chars(text: str | None) -> int:
    """글자·숫자만 센 수 — `#`·`|`·`-` 같은 서식 기호를 빼고 「내용」이 몇 글자인지(부풀림 계산용)."""
    return sum(ch.isalnum() for ch in text or "")


def item_text(item) -> str:
    """요소의 글. 표는 글이 셀 안에 따로 있어서 셀 글을 모은다."""
    if isinstance(item, TableItem):
        return " ".join(cell.text for cell in item.data.table_cells)
    return getattr(item, "text", "") or ""


def coverage(total_chars: int, missing: list[dict]) -> dict:
    """원문 반영률 = Docling 이 뽑은 글자 중 청크(글 또는 제목 사다리)에 들어간 비율."""
    lost = [m for m in missing if not m["heading"]]
    lost_chars = sum(m["chars"] for m in lost)
    return {"docling_chars": total_chars, "missing_chars": lost_chars, "missing_items": len(lost),
            "ratio": round((total_chars - lost_chars) / total_chars, 4) if total_chars else None}


def ocr_share(pdf_chars_: int, docling_chars: int) -> float | None:
    """Docling 글자 중 PDF 글자층에 없던 몫(대략) = 글자 인식(OCR)으로 나온 글로 추정.
    반영률은 "뽑힌 글이 청크에 들어갔나"만 보므로, 이 몫이 크면 글 자체가 맞는지는 따로 봐야 한다."""
    if not docling_chars:
        return None
    return round(max(0, docling_chars - pdf_chars_) / docling_chars, 2)


def ends_clean(text: str) -> bool:
    """청크가 문장 끝에서 끝났나(대략). 빈 청크는 끊김으로 치지 않는다."""
    t = text.rstrip()
    return not t or bool(SENTENCE_END.search(t))


def heading_in_context(headings: list[str], context: str) -> bool:
    """임베딩되는 글에 소속 제목이 실제로 들어 있나."""
    return any(h and h in context for h in headings)


def quality(rows: list[dict], used_content: int) -> dict:
    """방식끼리 값이 달라지는 지표: 문장 끊김 · 부풀림 · 제목 포함 · 평균 글자.
    부풀림 = 청크 내용 글자 합 ÷ 청크가 쓴 원본 내용 글자 − 1 (겹침·표 머리 반복·트리플릿으로 늘어난 몫, 서식 기호는 안 셈)."""
    n = len(rows)
    total = sum(r["chars"] for r in rows)
    content = sum(r["content_chars"] for r in rows)
    return {"break_ratio": round(sum(not r["clean_end"] for r in rows) / n, 4) if n else None,
            "inflation": round(max(0.0, content / used_content - 1), 4) if used_content else 0.0,
            "heading_ratio": round(sum(r["heading_in_context"] for r in rows) / n, 4) if n else None,
            "mean_chars": round(total / n, 1) if n else None, "max_chars": max((r["chars"] for r in rows), default=None)}
