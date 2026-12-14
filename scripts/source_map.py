"""형식과 무관한 「원본 요소 위치표가 붙은 글」 — 글만 자르는 청커(LangChain·자체 규칙)가 원본 요소를 되찾는 데 쓴다.

DoclingDocument 의 본문 요소를 읽는 순서대로 잇고(제목은 `#`, 표는 Markdown 표), 요소마다 글 속 위치를 기억한다.
PDF·docx·html 어느 형식에서 왔든 같은 방식으로 동작한다.
"""

import re

from docling_core.types.doc import ContentLayer, DocItem, DocItemLabel, DoclingDocument, ListItem, PictureItem, TableItem

from metrics import chars, content_chars, item_text

HEADINGS = {DocItemLabel.TITLE, DocItemLabel.SECTION_HEADER}
Span = tuple[int, int, DocItem]
INNER_MIN, INNER_SHARE = 100, 0.5  # 가정(2026-12-09 picture-inner-text) — 원본 글 100자 이상 · 설명이 그 낱말 절반 미만을 담을 때만 붙임


def is_heading(item) -> bool:
    return item.label in HEADINGS


def inner_text(doc, pic) -> str:
    """그림 속 글(그래프 축 · 지도 이름 · 그림이 된 표 칸 등) — 캡션은 Docling 이 따로 내보내므로 뺌"""
    captions = {c.cref for c in pic.captions}
    return "\n".join(t.text for t, _ in doc.iterate_items(root=pic, traverse_pictures=True)
                     if t is not pic and t.self_ref not in captions and (getattr(t, "text", "") or "").strip())


def picture_text(doc, pic, text: str | None = None) -> str:
    """그림 자리 글 = 설명(picture_read) · 설명이 그림 속 원본 글 낱말을 절반도 못 담으면 원본 글을 뒤에(P6 보완 —
    영어 설명만 남고 그림이 된 한국어 표 글이 빠졌음, F17). 설명이 없으면 빈 글(설명 없는 그림은 fill_inner_text 가 이미 채움)"""
    if text is None:  # text = 옛 결과의 그림 자리 글(text_rule_check — 옛 run.json 에 규칙만 얹어 볼 때)
        text = pic.meta.description.text if pic.meta and pic.meta.description else ""
    inner = inner_text(doc, pic) if text else ""
    if len(inner) >= INNER_MIN and misses(inner, text):
        text += "\n\n" + inner
    chart = chart_table(pic)
    if chart and misses(chart, text):
        text = f"{text}\n\n{chart}".strip()
    return text


def misses(extra: str, text: str) -> bool:
    """text 가 extra 의 낱말 절반도 못 담음"""
    words, said = re.findall(r"\w+", extra.lower()), set(re.findall(r"\w+", text.lower()))
    return sum(w in said for w in words) < INNER_SHARE * len(words)


def chart_table(pic) -> str:
    """워드 · PPT 차트의 숫자표(Docling 이 차트 자료에서 읽어 meta.tabular_chart 에 둠) → Markdown 표(2026-12-10 · 버려졌었음)"""
    chart = pic.meta.tabular_chart if pic.meta else None
    if chart is None or not chart.chart_data.table_cells:
        return ""
    tmp = DoclingDocument(name="chart")
    return tmp.add_table(data=chart.chart_data).export_to_markdown(doc=tmp).strip()


def list_text(item) -> str:
    """번호 목록 항목은 Docling 이 번호(「1.」 「(a)」 「가.」)를 글에서 떼어 marker 에 둠 → 다시 붙임(2026-12-09 ·
    워드 · PDF · HTML 번호가 청크에서 빠졌음). 글에 이미 번호가 있거나 글이 비면 그대로"""
    text = getattr(item, "text", "") or ""
    m = (item.marker or "").strip() if isinstance(item, ListItem) and item.enumerated else ""
    return f"{m} {text}" if m and text.strip() and not text.lstrip().startswith(m) else text


def source_text(doc) -> tuple[str, list[Span]]:
    """본문 요소를 읽는 순서대로 이은 글과, 요소마다 글 속 위치(시작, 끝, 요소)."""
    parts, spans, pos = [], [], 0
    for item, _ in doc.iterate_items():
        if not isinstance(item, DocItem):
            continue
        if isinstance(item, TableItem):
            text = item.export_to_markdown(doc=doc)
        elif isinstance(item, PictureItem):
            text = picture_text(doc, item)
        else:
            text = list_text(item)
            if is_heading(item) and text:
                text = f"# {text}"
        if not text.strip():
            continue
        spans.append((pos, pos + len(text), item))
        parts.append(text)
        pos += len(text) + 2  # 요소 사이 "\n\n"
    return "\n\n".join(parts), spans


def squash(text: str) -> tuple[str, list[int]]:
    """공백 뭉치를 공백 하나로 접은 글과, 접은 글 i 번째 글자의 원래 위치."""
    out, where, prev_space = [], [], False
    for i, ch in enumerate(text):
        if ch.isspace():
            if prev_space or not out:
                continue
            out.append(" ")
            prev_space = True
        else:
            out.append(ch)
            prev_space = False
        where.append(i)
    return "".join(out), where


def next_place(flat: str, needle: str, prev: int, end: int) -> int:
    """앞 조각(flat[prev:end]) 다음 조각의 자리. 같은 글이 되풀이돼도 앞 조각 안으로 되돌아가지 않게(조각 K):
    ① 바로 이어지는 자리 ② 겹침 — 앞 조각 시작 뒤에서 시작해 앞 조각 끝을 넘는 자리 중 가장 뒤(겹침이 가장 작은 것 —
    표 행처럼 같은 글이 되풀이될 때 가장 앞을 고르면 뒤 조각들이 따라 밀려 본문에 구멍이 남, 실측 ilpa) ③ 건너뛴 글 뒤 ④ 앞 조각 시작 뒤 아무 데나"""
    cont = end + 1 if flat[end:end + 1] == " " else end
    if flat.startswith(needle, cont):
        return cont
    best, k = -1, flat.find(needle, prev + 1)
    while 0 <= k <= end:
        if k + len(needle) > end:
            best = k
        k = flat.find(needle, k + 1)
    if best >= 0:
        return best
    k = flat.find(needle, end)
    return k if k >= 0 else flat.find(needle, prev + 1)


def locate(pieces: list[str], text: str) -> list[tuple[int, int] | None]:
    """청크 글마다 원래 글 속 (시작, 끝). 청커가 공백을 바꿔도 찾고, 겹침이 있어도 차례대로 찾는다. 못 찾으면 None.
    자르는 쪽이 자리를 알면(고정 길이 · 섞음 · 두 층) 그 자리를 쓰고, 이것은 자리를 못 받은 방식의 대체(조각 K)."""
    flat, where = squash(text)
    out, prev, end = [], -1, 0
    for piece in pieces:
        needle = " ".join(piece.split())
        k = (next_place(flat, needle, prev, end) if prev >= 0 else flat.find(needle)) if needle else -1
        if k < 0:
            out.append(None)
            continue
        out.append((where[k], where[k + len(needle) - 1] + 1))
        prev, end = k, k + len(needle)
    return out


def item_spans(chunk: str, at: tuple[int, int] | None, items: list, text: str, spans: list[Span]) -> list[list]:
    """청크가 요소마다 담은 범위 [요소 번호, 시작, 끝] — 본문 글(text) 속 자리. 청크 자리(at)를 알면 겹친 만큼,
    모르면(Docling 청커는 목록 번호를 붙이고 표를 3짝으로 써서 원문 조각이 아님) 요소 글이 통째로 들어 있을 때만 전체, 아니면 None"""
    where, flat, out = {it.self_ref: (s, e) for s, e, it in spans}, " ".join(chunk.split()), []
    for it in items:
        s, e = where.get(it.self_ref, (0, 0))
        if at:
            lo, hi = max(s, at[0]), min(e, at[1])
        else:
            whole = " ".join(text[s:e].removeprefix("# " if is_heading(it) else "").split()) in flat
            lo, hi = (s, e) if whole else (0, 0)
        out.append([it.self_ref, lo, hi] if lo < hi else [it.self_ref, None, None])
    return out


def heading_before(spans: list[Span], start: int) -> list[str]:
    """start 위치 바로 앞(또는 그 자리)의 제목 하나."""
    before = [it.text for s, _, it in spans if is_heading(it) and s <= start]
    return before[-1:]


def text_run(split, cuts=None):
    """split(text) → 조각 글 목록 을 받아 run(doc) 으로 만든다. 조각 글을 원문에서 찾아 원본 요소를 붙인다.
    cuts(text) → [(시작, 끝)] 를 주면 찾지 않고 그 자리를 그대로 씀(고정 길이 · 미끄럼 · Recursive — 조각 K). 줄마다 at 을 남김."""
    def run(doc):
        text, spans = source_text(doc)
        ats = (cuts(text) if text else []) if cuts else None  # cuts 가 None 을 내면(글이 안 맞음) 찾기로
        if ats is not None:
            pieces = [text[s:e] for s, e in ats]
        else:
            pieces = split(text) if text else []
            ats = locate(pieces, text)
        rows = []
        for piece, at in zip(pieces, ats):
            items = [it for s, e, it in spans if at and s < at[1] and e > at[0]]
            rows.append({"text": piece, "context": piece, "headings": heading_before(spans, at[0]) if at else [],
                         "items": items, "at": at})
        return {"rows": rows}
    return run


def joined_at(text: str, piece: str, spans: list) -> tuple[int, int] | None:
    """여러 자리(spans)로 만든 조각이 원문 한 덩어리 그대로면 그 자리 — 머리 반복 표 조각처럼 아니면 None"""
    if not spans:
        return None
    a, b = spans[0][0], spans[-1][1]
    return (a, b) if text[a:b] == piece else None


def groups(spans: list[Span], starts_group) -> list[list[Span]]:
    """요소를 차례대로 묶는다. starts_group(item) 이 참인 요소에서 새 묶음을 시작한다."""
    out: list[list[Span]] = []
    for span in spans:
        if not out or starts_group(span[2]):
            out.append([])
        out[-1].append(span)
    return out


def group_rows(doc, starts_group) -> list[dict]:
    """요소 묶음을 청크로. 임베딩 글에는 Docling 처럼 소속 제목을 앞에 붙인다."""
    text, spans = source_text(doc)
    rows = []
    for g in groups(spans, starts_group):
        body = text[g[0][0]:g[-1][1]]
        heads = heading_before(spans, g[0][0])
        context = "\n".join([h for h in heads if f"# {h}" not in body] + [body])
        rows.append({"text": body, "context": context, "headings": heads, "items": [it for _, _, it in g]})
    return rows


def doc_items(doc) -> list:
    """모든 층(본문 · 머리말 등)의 요소를 읽는 순서대로 — 엔진 · 실험이 같이 씀(2026-12-13 export_run 에서 옮김)"""
    return [it for it, _ in doc.iterate_items(included_content_layers=set(ContentLayer)) if isinstance(it, DocItem)]


def elements(doc) -> list[dict]:
    """원본 요소를 읽는 순서대로(글 보기 · 시험지 인용문 확인 — 자르지 않음). at = 본문 글 속 자리(표는 Markdown 자리) · 없으면 None"""
    where = {it.self_ref: [s, e] for s, e, it in source_text(doc)[1]}
    return [{"ref": it.self_ref, "label": it.label.value, "layer": it.content_layer.value,
             "text": item_text(it), "at": where.get(it.self_ref)} for it in doc_items(doc)]


# 결과 화면 재료(원본 위 자리 · 청크 밖 요소) — 2026-12-13 export_run 에서 옮김(공개판 화면이 실험 파일을 안 부르게)
HEADING_LABELS = {DocItemLabel.TITLE, DocItemLabel.SECTION_HEADER}


def box(prov, page_w: float, page_h: float) -> dict:
    """원본 위치를 쪽 크기 대비 0~1 비율(왼쪽 위 기준)로 바꾼다."""
    b = prov.bbox.to_top_left_origin(page_height=page_h)
    return {"page": prov.page_no, "x": b.l / page_w, "y": b.t / page_h,
            "w": (b.r - b.l) / page_w, "h": (b.b - b.t) / page_h}


def boxes(item, doc) -> list[dict]:
    return [box(p, doc.pages[p.page_no].size.width, doc.pages[p.page_no].size.height)
            for p in getattr(item, "prov", []) if p.page_no in doc.pages]


def covered(item, used: set[str], doc) -> bool:
    """자기나 조상(예: 그림·표 안의 글)이 청크에 들어갔으면 들어간 것으로 본다."""
    node = item
    while node is not None:
        if node.self_ref in used:
            return True
        node = node.parent.resolve(doc) if node.parent else None
    return False


def uncovered(doc, chunks: list[dict]) -> list[dict]:
    """이 전략의 어느 청크에도 안 들어간 원본 요소. 제목은 청크 메타(headings)로만 들어가니 따로 표시."""
    used = {ref for c in chunks for ref in c["refs"]}
    return [{"ref": it.self_ref, "label": it.label.value, "layer": it.content_layer.value,
             "heading": it.label in HEADING_LABELS, "chars": chars(item_text(it)),
             "content_chars": content_chars(item_text(it)),
             "text": item_text(it)[:200], "boxes": boxes(it, doc)}
            for it in doc_items(doc) if not covered(it, used, doc)]


def all_items(doc) -> list:
    """Docling 이 뽑은 요소 전부 — 그림 안 글(축 · 표지 글 등은 그림의 자식 요소)까지(2026-11-29 R2: 빼고 세서 「파싱 누락」을 크게 잡았음)"""
    return [it for it, _ in doc.iterate_items(included_content_layers=set(ContentLayer), traverse_pictures=True) if isinstance(it, DocItem)]
