"""DOCX 원본 위치 매핑(조각 R1) — Docling 요소를 원본 워드의 본문 문단 번호 · 표 번호 · 제목 단계(스타일)에 잇는다.

원본은 python-docx 로 읽음(Docling 이 이미 씀 · 새 의존성 아님). **원본에 있는 것만** — 찾지 못한 요소는 비움(지어내지 않음) · 쪽 번호는 워드에 없어 안 만듦.
- 본문 문단 번호: 본문(body)의 w:p 를 차례로 1부터(빈 문단 포함 · 표 안 문단 · 머리말 · 꼬리말은 뺌 — 표는 표 번호로)
- 표 번호: 본문에 바로 놓인 w:tbl 을 차례로 1부터(표 안 표는 뺌)
- 제목 단계: 문단 · 스타일(따라 올라가며)의 개요 수준 w:outlineLvl(0 = 1단계) · Title 스타일 = 0단계
- 잇기: Docling 글 요소를 읽는 차례로, 앞으로만(되돌아가지 않게) 원본 문단과 글(공백 · NFC 무시)이 같거나 그 문단 안에 들어 있으면(5자 이상) 잇는다
  — 한 문단을 Docling 이 여럿으로 나눈 것(하이퍼링크 등)은 같은 문단 번호 · 앞 WINDOW 문단 안에서 못 찾으면 비움
"""

import unicodedata
from pathlib import Path

from docling_core.types.doc import ContentLayer, DocItem, PictureItem, TableItem

WINDOW = 60
MIN_PART = 5
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def norm(text: str) -> str:
    return "".join(unicodedata.normalize("NFC", text or "").split())


def outline(style) -> int | None:
    """스타일(따라 올라가며)의 개요 수준 — Title 은 -1(제목 0단계)"""
    while style is not None:
        if style.style_id in ("Title", "Ttulo"):
            return -1
        lvl = style.element.find(f"{W}pPr/{W}outlineLvl")
        if lvl is not None:
            return int(lvl.get(f"{W}val"))
        style = style.base_style
    return None


def original(path: Path) -> tuple[list[dict], list[str]]:
    """본문 문단 [{n, text, level}] · 본문 표 첫 칸 글 목록"""
    import docx
    from docx.text.paragraph import Paragraph
    d = docx.Document(str(path))
    body, paras, tables = d.element.body, [], []
    for el in body.iter(f"{W}p", f"{W}tbl"):
        if el.tag == f"{W}tbl":
            if not any(a.tag == f"{W}tbl" for a in el.iterancestors()):
                tables.append(norm("".join(t.text or "" for t in el.iter(f"{W}t"))))  # 표 전체 글(안의 표 포함)
            continue
        if any(a.tag == f"{W}tbl" for a in el.iterancestors()):
            continue
        p = Paragraph(el, d)
        own = el.find(f"{W}pPr/{W}outlineLvl")
        level = int(own.get(f"{W}val")) if own is not None else outline(p.style)
        text = "".join(t.text or "" for t in el.iter(f"{W}t"))  # 하이퍼링크 · 고친 기록(삽입) 글까지 — p.text 는 빠뜨림 · 지운 글은 w:delText 라 안 셈
        paras.append({"n": len(paras) + 1, "text": norm(text), "level": None if level is None or level >= 9 else level + 1,
                      "math": el.find(f".//{M}oMath") is not None})
    return paras, tables


def same(t: str, p: dict, formula: bool, current: bool) -> bool:
    """Docling 글 t 가 원본 문단 p 에서 왔나 — 같음 · 한쪽이 다른 쪽에 듦(5자 이상 · Docling 이 붙인 자동 번호 「1 」 등) ·
    수식은 수식이 든 문단 · 5자 미만 조각(따옴표 · 마침표 등 인라인 조각)은 지금 문단 안에서만"""
    o = p["text"]
    if formula:
        return p["math"]
    if t == o:
        return True
    if len(t) < MIN_PART:
        return current and t in o
    return t in o or (len(o) >= MIN_PART and o in t)


def fill_between(texts: list, para: dict) -> None:
    """못 이은 짧은 조각(수식 문단 속 변수 이름 등)은 바로 앞 · 뒤에 이은 요소가 같은 문단일 때만 그 문단으로"""
    refs = [it.self_ref for it in texts if norm(getattr(it, "text", ""))]
    for i, r in enumerate(refs):
        if r in para:
            continue
        before = next((para[x] for x in reversed(refs[:i]) if x in para), None)
        after = next((para[x] for x in refs[i + 1:] if x in para), None)
        if before is not None and before == after:
            para[r] = before


def heading_paths(paras: list[dict]) -> dict[int, list[str]]:
    """문단 번호 → 그 앞 원본 제목들(스타일 단계) 사슬"""
    out, stack = {}, []
    for p in paras:
        if p["level"] is not None and p["text"]:
            stack = [(lv, t) for lv, t in stack if lv < p["level"]] + [(p["level"], p["text"])]
        out[p["n"]] = [t for _, t in stack]
    return out


def safe_link(doc, path: Path) -> dict:
    """link — 원본을 못 읽으면(Strict OOXML 등 python-docx 가 못 여는 판) 비운 결과와 까닭"""
    try:
        return link(doc, path)
    except Exception as e:  # 위치만 비우고 처리는 계속(지어내지 않음)
        return {"para": {}, "table": {}, "heads": {}, "stats": {"error": f"{type(e).__name__}: {str(e)[:120]}"}}


def link(doc, path: Path) -> dict:
    """{"para": 요소 주소 → 문단 번호, "table": 표 주소 → 표 번호, "heads": 문단 번호 → 제목 사슬, "stats"}"""
    paras, tables = original(path)
    para, j, used = {}, 0, set()
    texts = [it for it, _ in doc.iterate_items() if isinstance(it, DocItem) and not isinstance(it, (TableItem, PictureItem))
             and not any(isinstance(a, TableItem) for a in ancestors(doc, it))]
    for it in texts:
        t = norm(getattr(it, "text", ""))
        if not t:
            continue
        for k in range(j, min(j + WINDOW, len(paras))):
            if k == j and paras[k]["n"] in used and t == paras[k]["text"]:
                continue  # 이미 이은 문단과 글이 통째로 같으면 다음 문단(같은 글이 되풀이될 때 앞으로)
            if same(t, paras[k], it.label.value == "formula", k == j):
                para[it.self_ref], j = paras[k]["n"], k
                used.add(paras[k]["n"])
                break
    fill_between(texts, para)
    in_table, ti = {}, 0  # 원본에서는 표(서명 칸 같은 배치용 표) 안 글인데 Docling 이 본문 글로 꺼낸 것 → 그 표 번호(앞으로만)
    for it in texts:
        t = norm(getattr(it, "text", ""))
        if t and it.self_ref not in para:
            k = next((k for k in range(ti, min(ti + WINDOW, len(tables))) if t in tables[k]), None)
            if k is not None:
                in_table[it.self_ref], ti = k + 1, k
    table, i = dict(in_table), 0
    body_tables = [t for t in doc.tables if t.content_layer == ContentLayer.BODY]  # 머리말 · 꼬리말 표는 원본 본문에 없음
    for t in body_tables:  # 표: 비지 않은 칸 글이 모두 원본 표 글에 들어 있으면(빈 표끼리는 차례로) — 앞으로만
        cells = {norm(c.text) for c in t.data.table_cells} - {""}
        for k in range(i, min(i + WINDOW, len(tables))):
            if all(c in tables[k] for c in cells) and (cells or not tables[k]):
                table[t.self_ref], i = k + 1, k + 1
                break
    wanted = sum(bool(norm(getattr(it, "text", ""))) for it in texts)
    level = {p["n"]: p["level"] for p in paras}
    heads = [it.self_ref for it in texts if it.label.value in ("section_header", "title") and it.self_ref in para]
    return {"para": para, "table": table, "heads": heading_paths(paras),
            "stats": {"paragraphs": len(paras), "tables": len(tables), "items": wanted, "linked": len(para) + len(in_table), "in_table": len(in_table),
                      "docling_tables": len(body_tables), "linked_tables": len(table) - len(in_table),
                      "headings_linked": len(heads), "headings_with_style": sum(level[para[r]] is not None for r in heads)}}


def ancestors(doc, it):
    node = it.parent.resolve(doc) if it.parent else None
    while node is not None:
        yield node
        node = node.parent.resolve(doc) if node.parent else None
