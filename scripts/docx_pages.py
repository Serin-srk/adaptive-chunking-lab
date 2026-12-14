"""워드(.docx) 쪽 번호 — 같은 내용의 PDF 가 함께 있을 때만, PDF 에서 빌려 온다.

Docling 은 워드에 쪽을 안 준다. 워드 안의 쪽 넘김 표시는 컴퓨터마다 달라 PDF 쪽과 1~3쪽 어긋남(맞음 14% · 1%) →
워드 글을 PDF 쪽 글에서 찾아 한 쪽에서만 나오면 그 쪽, 못 찾으면 바로 앞 요소의 쪽(가린 시험 75~89% 맞음).
결정 2026-11-26 사용자 「PDF와 짝으로 들어온 워드만 쪽번호 빌려붙이는게 낫겠네」(내부 기록).
"""
import re
import unicodedata

KEY = 60  # 요소 글 앞 몇 글자로 찾나(공백 · 기호 뺀 글자)
SHORT = 15  # 이보다 짧은 글(번호 · 한 낱말)은 여러 쪽에 나와 찾지 않음


def squash(text: str) -> str:
    return re.sub(r"\W", "", unicodedata.normalize("NFC", text or "")).lower()


def item_text(item) -> str:
    if hasattr(item, "data") and getattr(item.data, "table_cells", None):  # 표 = 첫 글 있는 칸
        return next((c.text for c in item.data.table_cells if c.text.strip()), "")
    return getattr(item, "text", "") or ""


def page_texts(pdf_doc) -> dict[int, str]:
    pages: dict[int, list[str]] = {}
    for t in pdf_doc.texts:
        if t.prov:
            pages.setdefault(t.prov[0].page_no, []).append(squash(t.text))
    return {pg: "".join(v) for pg, v in pages.items()}


def borrow(items: list, pdf_pages: dict[int, str], found: set | None = None) -> tuple[dict[str, int], dict]:
    """워드 요소 self_ref → PDF 쪽. 한 쪽에서만 찾으면 그 쪽(found 에 넣음 = 실측), 아니면 앞 요소의 쪽(추정 · 맨 앞이면 처음 찾은 쪽)"""
    found_list, hit_set = [], found
    for item in items:
        key = squash(item_text(item))[:KEY]
        hit = [pg for pg, text in pdf_pages.items() if len(key) >= SHORT and key in text]
        found_list.append(hit[0] if len(hit) == 1 else None)
    first = next((pg for pg in found_list if pg), None)
    if first is None:
        return {}, {"찾음": 0, "앞 쪽을 따름": 0}
    pages, last = {}, first
    for item, pg in zip(items, found_list):
        last = pg or last
        pages[item.self_ref] = last
        if pg and hit_set is not None:
            hit_set.add(item.self_ref)
    n = sum(pg is not None for pg in found_list)
    return pages, {"찾음": n, "앞 쪽을 따름": len(items) - n}


def pages_from_pdf(word_doc, pdf_doc) -> tuple[dict[str, int], dict, set]:
    """(요소 → 쪽, 센 수, 쪽을 실제로 찾은 요소) — 나머지는 앞 쪽을 따른 추정"""
    from docling_core.types.doc import DocItem
    found: set = set()
    pages, n = borrow([it for it, _ in word_doc.iterate_items() if isinstance(it, DocItem)], page_texts(pdf_doc), found)
    return pages, n, found
