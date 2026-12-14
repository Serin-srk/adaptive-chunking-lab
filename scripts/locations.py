"""확장자별 원본 위치 — 청크 줄의 `loc` 칸(2026-11-28 사용자 지시 · D 단계와 함께).

**Docling 이 요소에 남긴 것과 원본 파일에서 유일하게 찾은 것만** 적는다 — 없는 위치는 만들지 않고 칸을 비움.
| 형식 | 칸 | 어디서 |
|---|---|---|
| PDF · 그림 | boxes [쪽, l, t, r, b] (원점 BOTTOMLEFT · pt) | 요소 prov · 쪽 · 요소 ID 는 청크의 pages · refs |
| PPTX | slides · objects [슬라이드, l, t, r, b] (원점 TOPLEFT · EMU) | 요소 prov(쪽 = 슬라이드) |
| XLSX | sheets · cells(「시트!D6:G12」 — 청크가 표 일부면 그 행만) | 시트 묶음 이름 · 표 prov(칸 좌표) |
| CSV | rows [처음, 끝](CSV 레코드 번호 · 머리 = 1) · columns(머리 칸) | 표 칸 |
| DOCX | heading_path · paragraphs [처음, 끝](Docling 읽은 차례) · tables(표 차례) + **source_paragraphs**(원본 본문 문단 번호) · **source_tables**(원본 표 번호) · **source_heading_path**(원본 스타일 제목) | 요소 차례 · 제목 단계 · 원본 docx(docx_map · R1) |
| HTML | heading_path · paths(Docling 요소 경로 — 원본 DOM 경로 아님) | 부모 사슬 |
| Markdown | heading_path · lines [처음, 끝](요소 글이 원본 한 줄에만 있을 때) | 원본 파일 |
"""

import re
from pathlib import Path

from docling_core.types.doc import DocItem, PictureItem, SectionHeaderItem, TableItem, TitleItem

import docx_map
import figures

KIND = {".pdf": "pdf", ".png": "pdf", ".jpg": "pdf", ".jpeg": "pdf", ".tif": "pdf", ".tiff": "pdf", ".pptx": "pptx",
        ".xlsx": "xlsx", ".csv": "csv", ".docx": "docx", ".html": "html", ".htm": "html", ".md": "md"}
MD_MARK = re.compile(r"^\s*(#+|[-*+]|\d+[.)]|>)\s+")


def column(n: int) -> str:
    """0 → A · 26 → AA"""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def heading_paths(doc) -> dict[str, list[str]]:
    """요소마다 그 앞 제목들의 단계 사슬(Docling level — 단계가 없으면 1단계로 봄)"""
    out, stack = {}, []
    for it, _ in doc.iterate_items():
        if isinstance(it, (TitleItem, SectionHeaderItem)):
            level = 0 if isinstance(it, TitleItem) else max(1, it.level)
            stack = [(lv, t) for lv, t in stack if lv < level] + [(level, it.text)]
        out[it.self_ref] = [t for _, t in stack]
    return out


def tree_path(doc, it) -> str:
    parts, node = [], it
    while node is not None:
        parts.append(node.self_ref)
        node = node.parent.resolve(doc) if node.parent else None
    return " > ".join(reversed(parts))


def md_lines(path: Path, items: list) -> dict[str, int]:
    """Markdown 요소 → 원본 줄 번호(1부터) — 요소 글(꾸밈 표시 뺌)이 정확히 한 줄에만 있을 때만"""
    lines = [MD_MARK.sub("", x).strip() for x in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    where: dict[str, list[int]] = {}
    for i, x in enumerate(lines, 1):
        where.setdefault(x, []).append(i)
    return {it.self_ref: hit[0] for it in items if (hit := where.get((getattr(it, "text", "") or "").strip())) and len(hit) == 1}


class Index:
    """문서 하나의 위치 재료 — 청크마다 of(items, cuts) 로 loc 칸을 만듦"""

    def __init__(self, doc, path: Path, src: str, spans: list):
        self.doc, self.kind = doc, KIND.get(path.suffix.lower())
        items = [it for it, _ in doc.iterate_items() if isinstance(it, DocItem)]
        self.heads = heading_paths(doc)
        paras = [x for x in items if not isinstance(x, (TableItem, PictureItem))]
        self.order = {it.self_ref: i for i, it in enumerate(paras, 1)}
        self.table_no = {t.self_ref: i for i, t in enumerate(doc.tables, 1)}
        self.at = {it.self_ref: (s, e) for s, e, it in spans}
        self.src = src
        self.lines = md_lines(path, items) if self.kind == "md" and path.is_file() else {}
        self.docx = docx_map.safe_link(doc, path) if self.kind == "docx" and path.is_file() else None  # 원본 문단 · 표 번호(R1)

    def table_rows(self, t, cuts: list) -> tuple[int, int] | None:
        """청크 자리(cuts)가 덮는 표의 행(0부터 · 머리 = 0) — Markdown 줄 수가 행 + 1(구분 줄)과 다르면 None"""
        s, e = self.at.get(t.self_ref, (None, None))
        if s is None or not cuts or self.src[s:e].count("\n") + 1 != t.data.num_rows + 1:
            return None
        rows = set()
        for a, b in cuts:
            lo, hi = max(a, s), min(b, e)
            if lo < hi:
                first, last = self.src[s:lo].count("\n"), self.src[s:hi - 1].count("\n")
                rows |= {max(0, k - 1) if k else 0 for k in range(first, last + 1)}
        return (min(rows), max(rows)) if rows else None

    def table_loc(self, t, cuts: list) -> dict:
        part = self.table_rows(t, cuts) or (0, t.data.num_rows - 1)
        if self.kind == "xlsx" and t.prov:
            b = t.prov[0].bbox
            sheet = t.parent.resolve(self.doc).name if t.parent else None
            return {"sheet": sheet, "cell": f"{sheet}!{column(int(b.l))}{int(b.t) + part[0] + 1}:{column(int(b.r) - 1)}{int(b.t) + part[1] + 1}"}
        if self.kind == "csv":
            head = [c.text for c in t.data.table_cells if c.start_row_offset_idx == 0]
            return {"rows": [part[0] + 1, part[1] + 1], "columns": head}
        return {}

    def docx_loc(self, refs: list) -> dict:
        """원본 워드의 본문 문단 번호 [처음, 끝] · 표 번호 · 스타일 제목 사슬 — 못 이은 요소는 빼고, 하나도 없으면 None"""
        nums = [self.docx["para"][r] for r in refs if r in self.docx["para"]]
        return {"source_paragraphs": [min(nums), max(nums)] if nums else None,
                "source_tables": sorted({self.docx["table"][r] for r in refs if r in self.docx["table"]}),
                "source_heading_path": self.docx["heads"].get(min(nums), []) if nums else None}

    def of(self, items: list, cuts: list) -> dict:
        refs = [it.self_ref for it in items]
        loc = {"heading_path": self.heads.get(refs[0], []) if refs else []}
        figs = [{"ref": it.self_ref, "type": k[0], "confidence": k[1]} for it in items if isinstance(it, PictureItem) and (k := figures.kind_of(it))]
        if figs:
            loc["figures"] = figs  # 이 청크의 그림 종류(R4 · figures.json 에 자세히)
        prov = [(p.page_no, *[round(x, 1) for x in p.bbox.as_tuple()]) for it in items for p in getattr(it, "prov", [])]
        if self.kind == "pdf":
            loc["boxes"] = [list(x) for x in prov]
        elif self.kind == "pptx":
            loc |= {"slides": sorted({x[0] for x in prov}), "objects": [list(x) for x in prov]}
        elif self.kind == "docx":
            nums = [self.order[r] for r in refs if r in self.order]
            loc |= {"paragraphs": [min(nums), max(nums)] if nums else None, "tables": [self.table_no[r] for r in refs if r in self.table_no]}
            loc |= self.docx_loc(refs) if self.docx else {}
        elif self.kind == "html":
            loc["paths"] = list(dict.fromkeys(tree_path(self.doc, it) for it in items))[:10]
        elif self.kind == "md":
            nums = [self.lines[r] for r in refs if r in self.lines]
            loc["lines"] = [min(nums), max(nums)] if nums else None
        tabs = [self.table_loc(it, cuts) for it in items if isinstance(it, TableItem)]
        if self.kind == "xlsx":
            loc |= {"sheets": sorted({t["sheet"] for t in tabs if t.get("sheet")}), "cells": [t["cell"] for t in tabs if "cell" in t]}
        elif self.kind == "csv" and tabs:
            loc |= tabs[0]
        return loc
