"""워드 · PPT SmartArt 글 넣기 — Docling 2.152 는 SmartArt(도형 다이어그램)를 안 읽음 → 원본 파일의 다이어그램 자료(diagrams/dataN.xml)
에서 도형 글을 연결 순서대로 읽어, 그 슬라이드(PPT) · 그 문단 뒤(워드)에 새 글 요소로 넣는다. 원본에 있는 글만 · 새 요소는 목록 끝에
붙어 기존 요소 번호는 그대로. 이미 Docling 글에 절반 넘게 있으면 안 넣음(나중 판이 읽게 되면 두 번 안 들어가게).
repair.run 이 워드 · PPT 일 때 부름(2026-12-10 · 처리된 문서 3개 · 도형 글 238 중 약 190 이 없었음).
"""
import re
import zipfile
from pathlib import Path, PurePosixPath

from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, ProvenanceItem
from lxml import etree

import source_text

DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SAFE = etree.XMLParser(resolve_entities=False, no_network=True)
KEEP = 0.5  # 도형 글 줄이 Docling 글에 이 몫 넘게 이미 있으면 안 넣음(가정)


def nodes(data: bytes) -> list[str]:
    """도형 글 — 문서(doc) 점에서 parOf 연결을 srcOrd 순서로 따라감(ptLst 순서는 만든 순서라 화면 순서와 다를 수 있음)"""
    root = etree.fromstring(data, SAFE)
    pts = {p.get("modelId"): p for p in root.iter(f"{{{DGM}}}pt")}
    kids: dict[str, list] = {}
    for c in root.iter(f"{{{DGM}}}cxn"):
        if c.get("type") in (None, "parOf"):
            kids.setdefault(c.get("srcId"), []).append((int(c.get("srcOrd") or 0), c.get("destId")))
    start = next((k for k, p in pts.items() if p.get("type") == "doc"), None)
    order, stack = [], [start] if start else []
    while stack:
        k = stack.pop()
        order.append(k)
        stack += [d for _, d in sorted(kids.get(k, []), reverse=True)]
    order += [k for k in pts if k not in order]  # 연결에 없는 점도 뒤에(빠뜨리지 않게)
    out = []
    for k in order:
        p = pts.get(k)
        if p is None or p.get("type") not in (None, "node", "asst"):
            continue
        for para in p.iter(f"{{{A}}}p"):
            text = "".join(t.text or "" for t in para.iter(f"{{{A}}}t")).strip()
            if text:
                out.append(text)
    return out


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    """관계 id → 같은 압축 안 부품 경로"""
    pp = PurePosixPath(part)
    name = str(pp.parent / "_rels" / f"{pp.name}.rels")
    if name not in z.namelist():
        return {}
    out = {}
    for r in etree.fromstring(z.read(name), SAFE).iter(f"{{{REL}}}Relationship"):
        target = PurePosixPath(pp.parent, r.get("Target")).as_posix()
        parts = []
        for s in target.split("/"):
            parts = parts[:-1] if s == ".." else parts + [s]
        out[r.get("Id")] = "/".join(parts)
    return out


def found(path: Path) -> list[dict]:
    """[{slide | after, text, box?}] — PPT 는 슬라이드 번호 · 틀 자리(EMU) · 워드는 바로 앞 글 있는 문단 글"""
    z, out = zipfile.ZipFile(path), []
    if path.suffix.lower() == ".pptx":
        pres = "ppt/presentation.xml"
        rels = _rels(z, pres)
        ids = [s.get(f"{{{R}}}id") for s in etree.fromstring(z.read(pres), SAFE).iter(f"{{{P}}}sldId")]
        for n, rid in enumerate(ids, 1):
            part = rels[rid]
            srels = _rels(z, part)
            for frame in etree.fromstring(z.read(part), SAFE).iter(f"{{{P}}}graphicFrame"):
                dm = next(frame.iter(f"{{{DGM}}}relIds"), None)
                if dm is None or srels.get(dm.get(f"{{{R}}}dm")) not in z.namelist():
                    continue
                xfrm = frame.find(f"{{{P}}}xfrm")  # 틀 자리 — a:ext 는 extLst 안에도 있어 xfrm 아래만
                off, ext = (None, None) if xfrm is None else (xfrm.find(f"{{{A}}}off"), xfrm.find(f"{{{A}}}ext"))
                box = None if off is None or ext is None else [int(off.get("x")), int(off.get("y")), int(off.get("x")) + int(ext.get("cx")), int(off.get("y")) + int(ext.get("cy"))]
                out.append({"slide": n, "box": box, "text": "\n".join(nodes(z.read(srels[dm.get(f"{{{R}}}dm")])))})
    elif path.suffix.lower() == ".docx":
        part = "word/document.xml"
        rels, before = _rels(z, part), ""
        for para in etree.fromstring(z.read(part), SAFE).iter(f"{{{W}}}p"):
            for dm in para.iter(f"{{{DGM}}}relIds"):
                if rels.get(dm.get(f"{{{R}}}dm")) in z.namelist():
                    out.append({"after": before, "text": "\n".join(nodes(z.read(rels[dm.get(f"{{{R}}}dm")])))})
            own = "".join(t.text or "" for t in para.iter(f"{{{W}}}t")).strip()
            before = own or before
    return [d for d in out if d["text"]]


def _anchor(doc, d: dict):
    """끼워 넣을 자리(이 요소 뒤) · 부모 — PPT 는 그 슬라이드 묶음의 마지막 요소 · 워드는 앞 문단 글로 시작하는 첫 요소"""
    if "slide" in d:
        group = next((g for g in doc.groups if g.name == f"slide-{d['slide'] - 1}"), None)
        if group is None:
            return None, None
        return (group.children[-1].resolve(doc) if group.children else None), group
    want = source_text.squash(d["after"])[:40]
    if want:
        for it, _ in doc.iterate_items():
            if want and source_text.squash(getattr(it, "text", "") or "").startswith(want):
                return it, None
    return None, None


def add(doc, path: Path) -> list[dict]:
    """넣은 것마다 changes 줄(step 「복구」 · kind SmartArt) — 넣을 자리를 못 찾으면 문서 끝에"""
    have, changes = source_text.squash(" ".join(getattr(it, "text", "") or "" for it, _ in doc.iterate_items(traverse_pictures=True))), []
    for d in found(path):
        lines = [source_text.squash(x) for x in d["text"].split("\n")]
        if sum(x in have for x in lines) > KEEP * len(lines):  # 도형 글 줄 절반 넘게 이미 있음
            continue
        prov = None
        if d.get("box") and d["slide"] in doc.pages:
            l, t, r, b = d["box"]
            prov = ProvenanceItem(page_no=d["slide"], bbox=BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.TOPLEFT), charspan=(0, len(d["text"])))
        sib, parent = _anchor(doc, d)
        new = (doc.insert_text(sibling=sib, label=DocItemLabel.TEXT, text=d["text"], prov=prov) if sib is not None else
               doc.add_text(label=DocItemLabel.TEXT, text=d["text"], prov=prov, parent=parent))
        changes.append({"step": "복구", "kind": "SmartArt", "page": d.get("slide"), "ref": new.self_ref, "after": d["text"][:200],
                        "placement": "슬라이드 끝" if "slide" in d else ("앞 문단 뒤" if sib is not None else "문서 끝")})
    return changes
