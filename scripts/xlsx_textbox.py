"""엑셀 글상자 글 넣기(장부 P25) — Docling 2.152 는 시트 위 도형(글상자)을 안 읽음 → 원본 xl/drawings/drawingN.xml 의 도형 글을
그 시트 끝에 새 글 요소로. 원본에 있는 글만 · 새 요소는 목록 끝에 붙어 기존 요소 번호는 그대로 · 이미 Docling 글에 절반 넘게 있으면 안 넣음.
repair.run 이 엑셀일 때 부름(2026-12-10 · 엑셀 47개 중 10개 · R18 4월판 설명 문단 약 1,100자가 없었음 · 내부 기록).
큰 엑셀(표 목록 길)은 Docling 을 안 거쳐 여기 안 옴.
"""
import zipfile
from pathlib import Path

from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, ProvenanceItem
from lxml import etree

import smartart
import source_text

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
A, R, SAFE = smartart.A, smartart.R, smartart.SAFE


def _box(anchor) -> list[int] | None:
    """칸 단위 상자 [왼 열, 위 행, 오른 열, 아래 행] — Docling 엑셀 prov 와 같은 단위 · twoCellAnchor 만(나머지는 None)"""
    f, t = anchor.find(f"{{{XDR}}}from"), anchor.find(f"{{{XDR}}}to")
    if f is None or t is None:
        return None
    n = lambda e, k: int(e.findtext(f"{{{XDR}}}{k}") or 0)  # noqa: E731
    return [n(f, "col"), n(f, "row"), n(t, "col") + 1, n(t, "row") + 1]


def found(path: Path) -> list[dict]:
    """[{sheet, text, box}] — 시트 차례대로 · 한 앵커(묶은 도형 포함)의 글상자 글을 문단마다 줄로"""
    z, out = zipfile.ZipFile(path), []
    book = "xl/workbook.xml"
    rels = smartart._rels(z, book)
    for sh in etree.fromstring(z.read(book), SAFE).iter(f"{{{S}}}sheet"):
        part = rels.get(sh.get(f"{{{R}}}id"))
        if part not in z.namelist():
            continue
        for draw in smartart._rels(z, part).values():
            if "/drawings/drawing" not in draw or draw not in z.namelist():
                continue
            for anchor in etree.fromstring(z.read(draw), SAFE):
                lines = ["".join(t.text or "" for t in p.iter(f"{{{A}}}t")).strip()
                         for sp in anchor.iter(f"{{{XDR}}}sp") for p in sp.iter(f"{{{A}}}p")]
                text = "\n".join(x for x in lines if x)
                if text:
                    out.append({"sheet": sh.get("name"), "text": text, "box": _box(anchor)})
    return out


def add(doc, path: Path) -> list[dict]:
    """넣은 것마다 changes 줄(step 「복구」 · kind 글상자) — 그 시트 묶음을 못 찾으면 문서 끝에"""
    have, changes = source_text.squash(" ".join(getattr(it, "text", "") or "" for it, _ in doc.iterate_items())), []
    sheets = {g.name: g for g in doc.groups if g.label == "sheet"}
    for d in found(path):
        lines = [source_text.squash(x) for x in d["text"].split("\n")]
        if sum(x in have for x in lines) > smartart.KEEP * len(lines):
            continue
        group = sheets.get(d["sheet"])
        page = next((p.page_no for c in (group.children if group else []) for p in getattr(c.resolve(doc), "prov", [])[:1]), None)
        prov = None
        if page is not None and d["box"]:
            l, t, r, b = d["box"]
            prov = ProvenanceItem(page_no=page, bbox=BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.TOPLEFT), charspan=(0, len(d["text"])))
        new = doc.add_text(label=DocItemLabel.TEXT, text=d["text"], prov=prov, parent=group)
        changes.append({"step": "복구", "kind": "글상자", "page": page, "ref": new.self_ref, "after": d["text"][:200],
                        "placement": f"시트 「{d['sheet']}」 끝" if group else "문서 끝"})
    return changes
