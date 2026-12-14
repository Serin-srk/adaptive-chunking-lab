"""표 단위 청킹 두 방식 — 표를 따로 떼어 행 묶음으로 자르고(머리줄 반복), 표 밖 글은 Docling Hybrid 로 자른다.

- table_aware: 표 하나(한도 안이면 통째) 또는 행 묶음 = 청크. 행은 절대 중간에서 자르지 않는다.
- table_parent: 위와 같은 행들로 찾고, 넘길 글(부모)은 표 전체 / 표 밖 글은 그 절(제목~다음 제목).
입력은 DoclingDocument 뿐이다(PDF 전용 코드 없음). 모듈 등록은 `strategies.py` 담당.
"""

from docling.chunking import HybridChunker
from docling_core.transforms.chunker.hierarchical_chunker import ChunkingDocSerializer, ChunkingSerializerProvider
from docling_core.transforms.serializer.base import BaseTableSerializer
from docling_core.transforms.serializer.common import create_ser_result
from docling_core.types.doc import ContentLayer, SectionHeaderItem, TableItem, TitleItem

from source_map import groups, is_heading, source_text
from strategies import docling_rows, entry, sized

HEADER_JOIN = " - "


class SkipTableSerializer(BaseTableSerializer):
    """표를 글로 만들지 않는다 — 표는 이 모듈이 따로 청크로 만들므로 Hybrid 쪽에서는 비워 중복을 막는다."""

    def serialize(self, *, item, doc_serializer, doc, **kwargs):
        doc_serializer.serialize_captions(item=item, **kwargs)  # 캡션은 표 청크가 가져가니 같이 건너뜀(visited 표시)
        return create_ser_result()


class SkipTableProvider(ChunkingSerializerProvider):
    def get_serializer(self, doc):
        return ChunkingDocSerializer(doc=doc, table_serializer=SkipTableSerializer())


def has_tables(doc):
    return None if doc.tables else "표가 없는 문서"


# ---------- 표 읽기 ----------

def cell_text(cell, doc) -> str:
    return cell._get_text(doc=doc).replace("\n", " ").replace("|", "\\|").strip()


def md_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def read_table(item: TableItem, doc) -> tuple[list[str], list[str]]:
    """표를 (머리줄 Markdown 두 줄, 본문 행 Markdown 줄들)로. 머리 = 앞에서부터 column_header 칸이 시작하는 행들(없으면 첫 행)."""
    grid = [[cell_text(c, doc) for c in row] for row in item.data.grid]
    flags = item.data.grid
    n = 0
    while n < len(grid) and any(c.column_header and c.start_row_offset_idx == n for c in flags[n]):
        n += 1
    n = min(max(n, 1), len(grid))
    cols = []
    for j in range(item.data.num_cols):
        parts: list[str] = []
        for row in grid[:n]:
            if row[j] and (not parts or parts[-1] != row[j]):
                parts.append(row[j])
        cols.append(HEADER_JOIN.join(parts))
    head = [md_row(cols), md_row(["---"] * len(cols))]
    return head, [md_row(r) for r in grid[n:] if any(r)]


def table_infos(doc) -> list[dict]:
    """표마다 (표, 캡션 글, 소속 제목들, 표와 캡션 요소들, 읽는 순서 위치)."""
    out, heads, order = [], {}, {}
    for pos, (item, _) in enumerate(doc.iterate_items()):
        order[item.self_ref] = pos
        if isinstance(item, TitleItem | SectionHeaderItem):
            level = item.level if isinstance(item, SectionHeaderItem) else 0
            heads = {k: v for k, v in heads.items() if k < level} | {level: item.text}
        elif isinstance(item, TableItem):
            caps = [c.resolve(doc) for c in item.captions]
            out.append({"item": item, "caption": item.caption_text(doc).strip(), "headings": [heads[k] for k in sorted(heads)],
                        "items": [item, *caps], "order": pos})
    return out


# ---------- 표 → 청크 ----------

def row_groups(count, build, rows: list[str], size: int) -> list[list[str]]:
    """행을 앞에서부터 담다가 (머리·제목 붙인 글이) 한도를 넘기면 새 묶음. 행 하나가 한도보다 커도 그 행만으로 한 묶음(자르지 않음)."""
    out: list[list[str]] = []
    cur: list[str] = []
    for r in rows:
        if cur and count(build(cur + [r])) > size:
            out.append(cur)
            cur = []
        cur.append(r)
    return out + ([cur] if cur else [])


def table_rows(doc, tokenizer, size: int) -> list[dict]:
    rows = []
    for t in table_infos(doc):
        head, body = read_table(t["item"], doc)
        if not body and not head[0].strip("| "):
            continue  # 글자가 하나도 없는 표
        prefix = "\n".join(t["headings"] + ([t["caption"]] if t["caption"] else []))

        def build(part, head=head, prefix=prefix):
            return "\n".join(([prefix] if prefix else []) + head + part)

        for part in row_groups(tokenizer.count_tokens, build, body, size) or [[]]:
            text = "\n".join(head + part)
            rows.append({"text": text, "context": build(part), "headings": t["headings"], "items": t["items"],
                         "_at": t["order"]})
    return rows


def table_aware_run(chunker: HybridChunker, size: int):
    def run(doc):
        # 그림 안 글·머리말 층까지 순서에 넣는다 — Hybrid 청크가 그런 요소를 담으면 기본 순회에는 없어 KeyError 가 났다(2026-11-24 doc 14)
        every = doc.iterate_items(traverse_pictures=True, included_content_layers=set(ContentLayer))
        order = {it.self_ref: i for i, (it, _) in enumerate(every)}
        rows = docling_rows(chunker, doc)
        for r in rows:
            r["_at"] = min((order[it.self_ref] for it in r["items"] if it.self_ref in order), default=len(order))
        rows = sorted(rows + table_rows(doc, chunker.tokenizer, size), key=lambda r: r["_at"])  # 정렬은 안정 — 표 행끼리 순서 유지
        for r in rows:
            del r["_at"]
        return {"rows": rows}
    return run


def table_parent_run(base):
    """찾는 글은 base 와 같고, 넘길 글: 표 행 → 그 표 전체(캡션+Markdown 표), 표 밖 글 → 그 절."""
    def run(doc):
        rows = base(doc)["rows"]
        text, spans = source_text(doc)
        sections = groups(spans, is_heading)
        owner = {it.self_ref: k for k, g in enumerate(sections) for _, _, it in g}
        parents = [{"text": text[g[0][0]:g[-1][1]], "items": [it for _, _, it in g]} for g in sections]
        whole = {}
        for t in table_infos(doc):
            head, body = read_table(t["item"], doc)
            whole[t["item"].self_ref] = len(parents)
            parents.append({"text": "\n".join(([t["caption"]] if t["caption"] else []) + head + body), "items": t["items"]})
        for r in rows:
            first = r["items"][0]
            r["parent"] = whole[first.self_ref] if isinstance(first, TableItem) else next(
                (owner[it.self_ref] for it in r["items"] if it.self_ref in owner), None)
        return {"rows": rows, "parents": parents}
    return run


def table_sized(tokenizer, size: int) -> dict:
    """크기 size 를 정하는 표 단위 방식 2개."""
    chunker = HybridChunker(tokenizer=sized(tokenizer, size), serializer_provider=SkipTableProvider())
    params = {"토크나이저": tokenizer.get_tokenizer().name_or_path, "토큰 한도": size,
              "표 처리": "표 하나 = 청크(한도 안) / 한도 넘으면 행 묶음, 묶음마다 머리줄·캡션·제목 반복",
              "표 밖 글": "HybridChunker (표 제외)", "입력": "DoclingDocument"}
    over = "행 하나(머리줄·캡션·제목 포함)가 한도보다 크면 그 행만 한 청크로 두고 자르지 않음(한도 초과로 집계됨)."
    run = table_aware_run(chunker, size)
    return {
        "table_aware": entry(f"표 단위 · {size}", "자체+Docling", "표 단위 묶기",
                             f"표는 따로 떼어 청크로(크면 행 묶음마다 머리줄 반복), 표 밖 글은 Hybrid. 행은 중간에서 안 자름. {over}",
                             params, run, has_tables),
        "table_parent": entry(f"표 단위 + Parent · {size}", "자체+Docling", "표 단위 묶기 + Parent",
                              f"표 단위로 찾고, 찾으면 표 행은 그 표 전체를, 표 밖 글은 그 절(제목~다음 제목)을 돌려줌. {over}",
                              params | {"Parent": "표 → 표 전체 / 글 → 절"}, table_parent_run(run), has_tables),
    }
