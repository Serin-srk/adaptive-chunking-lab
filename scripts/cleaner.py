"""문서 정리기 — Docling 결과(DoclingDocument)를 청킹 전에 고친다. Docling 자체는 고치지 않는다(limits.md 결정 C).

고치는 것 (내부 기록 3·4·5행):
1. 수식 글이 비어 있으면 원문(orig)으로 채운다
2. 머리말(부가층)로 빠진 별지·서식·별첨 제목 중 문서에 한 번만 나오는 것을 본문 제목으로 되살린다
3. 수학용 글자(𝐼𝐷𝐶 처럼 워드 수식이 PDF 로 오며 생김)를 보통 글자로 — 검색어 「IDC」에 걸리게. 원문(orig)은 그대로 둔다
굵게·밑줄 문단을 제목으로 올리는 것은 해 봤다가 뺐다 — 계약서 표지 문구까지 제목이 되어 정확도가 내려감
(2026-11-25, 내부 기록)
요소 번호(#/texts/N)는 바꾸지 않는다 — 시험지 근거(evidence_refs)가 그 번호를 가리킨다.
"""

import re
import unicodedata
from collections import Counter

from docling_core.types.doc import ContentLayer, DocItemLabel, FormulaItem, SectionHeaderItem
from docling_core.types.doc.document import RefItem

FORM = re.compile(r"별지|별첨|별표|서식|Annex|Appendix", re.IGNORECASE)
MAX_HEADING = 80  # 글자. 이보다 길면 제목이 아니라 문단으로 본다 (가정)


def fill_formulas(doc) -> int:
    filled = [t for t in doc.texts if isinstance(t, FormulaItem) and not t.text.strip() and (t.orig or "").strip()]
    for t in filled:
        t.text = t.orig
    return len(filled)


def plain_math_letters(doc) -> int:
    """수학용 글자 칸(U+1D400~1D7FF)만 NFKC 로 보통 글자로. 글 전체 NFKC 는 ① → 1 · x² → x2 처럼 뜻을 바꿔서 안 씀.
    shortcut: 표 칸 글은 안 바꿈, 표 안 수식이 검색에 걸리지 않는 게 보이면 표 칸까지 넓힐 것"""
    changed = 0
    for t in doc.texts:
        new = "".join(unicodedata.normalize("NFKC", c) if 0x1D400 <= ord(c) <= 0x1D7FF else c for c in t.text)
        if new != t.text:
            t.text, changed = new, changed + 1
    return changed


def to_heading(doc, item, parent: RefItem) -> None:
    """같은 번호 자리에 제목(SectionHeaderItem)을 바꿔 끼운다 — 번호가 그대로라 다른 요소의 참조가 안 깨진다."""
    doc.texts[int(item.self_ref.rsplit("/", 1)[1])] = SectionHeaderItem(
        level=1, self_ref=item.self_ref, parent=parent, children=item.children, content_layer=ContentLayer.BODY,
        prov=item.prov, orig=item.orig, text=item.text, formatting=item.formatting, hyperlink=item.hyperlink)


def first_page(doc, node) -> int | None:
    """node 아래 본문 요소의 첫 쪽. 본문 요소가 없으면(머리말 등) None — 자리 찾기에서 건너뛴다."""
    pages = [p.page_no for it, _ in doc.iterate_items(root=node, with_groups=False) for p in getattr(it, "prov", [])]
    return min(pages, default=None)


def revive_form_titles(doc) -> int:
    """반복되지 않는 머리말 중 별지·서식 꼴 → 그 쪽 본문 맨 앞의 제목으로. 쪽마다 반복되는 진짜 머리말은 그대로."""
    seen = Counter(t.text.strip() for t in doc.texts if t.content_layer == ContentLayer.FURNITURE)
    picked = [t for t in doc.texts if t.label == DocItemLabel.PAGE_HEADER and t.content_layer == ContentLayer.FURNITURE
              and t.prov and seen[t.text.strip()] == 1 and len(t.text) <= MAX_HEADING and FORM.search(t.text)]
    for t in picked:
        old = t.parent.resolve(doc)
        old.children = [c for c in old.children if c.cref != t.self_ref]
        page = t.prov[0].page_no
        at = next((i for i, c in enumerate(doc.body.children) if (p := first_page(doc, c.resolve(doc))) is not None and p >= page),
                  len(doc.body.children))
        doc.body.children.insert(at, RefItem(cref=t.self_ref))
        to_heading(doc, t, RefItem(cref=doc.body.self_ref))
    return len(picked)


def clean(doc) -> dict:
    """doc 를 그 자리에서 고치고, 고친 개수를 돌려준다(run.json · 파이프라인 meta 에 남김)."""
    return {"수식 글 채움": fill_formulas(doc), "서식 제목 되살림": revive_form_titles(doc),
            "수학 글자 바꿈": plain_math_letters(doc)}
