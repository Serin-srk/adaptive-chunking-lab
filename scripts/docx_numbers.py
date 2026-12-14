"""워드 번호 다시 세기(2026-12-10 · 내부 기록) — Docling 2.152 는 워드 번호를 스스로 다시 세다 틀림
(목차 번호로 판단한 5문서 중 3: R10 「1 → 4.1」 · EDPB 하나씩 밀림 · Bases 40/48). 원본 numbering.xml · styles.xml 로 워드처럼 세어,
docx_map 이 이은 요소의 번호(목록 marker · 제목 · 글 앞 번호)를 바꾼다. 원본 글에 손으로 친 번호 · 글머리표 · 모르는 숫자 꼴은 그대로.
repair.run 이 워드일 때 부름(`--repair none` 이면 끔).
"""
import re
import zipfile
from pathlib import Path

from docling_core.types.doc import ListItem
from lxml import etree

import docx_map

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SAFE = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
LEAD = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?(?:\s+|$)")  # Docling 이 제목 앞에 붙인 번호 「4.1 」


def val(el, path: str, default=None):
    x = el.find(path) if el is not None else None
    return x.get(f"{W}val") if x is not None else default


def roman(n: int) -> str:
    out = ""
    for v, s in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out, n = out + s, n - v
    return out


def letter(n: int) -> str:
    return chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""  # 워드: 27 → aa


FMT = {"decimal": str, "decimalZero": lambda n: f"{n:02d}", "lowerLetter": letter, "upperLetter": lambda n: letter(n).upper(),
       "lowerRoman": roman, "upperRoman": lambda n: roman(n).upper()}


def definitions(z: zipfile.ZipFile) -> tuple[dict, dict, dict]:
    """스타일 {id: (basedOn, numId, ilvl)} · 번호 정의 {abstractNumId: {"lvl": {단계: lvl}, "link": numStyleLink}} · num {numId: (abstractNumId, {단계: start}, {단계: lvl})}"""
    styles, abstracts, nums = {}, {}, {}
    if "word/styles.xml" in z.namelist():
        for s in etree.fromstring(z.read("word/styles.xml"), SAFE).iter(f"{W}style"):
            ppr = s.find(f"{W}pPr")
            styles[s.get(f"{W}styleId")] = (val(s, f"{W}basedOn"), val(ppr, f"{W}numPr/{W}numId"), val(ppr, f"{W}numPr/{W}ilvl"))
    if "word/numbering.xml" in z.namelist():
        root = etree.fromstring(z.read("word/numbering.xml"), SAFE)
        for a in root.iter(f"{W}abstractNum"):
            abstracts[a.get(f"{W}abstractNumId")] = {"lvl": {int(lv.get(f"{W}ilvl")): lv for lv in a.iter(f"{W}lvl")},
                                                     "link": val(a, f"{W}numStyleLink")}
        for n in root.iter(f"{W}num"):
            over = {int(o.get(f"{W}ilvl")): o for o in n.iter(f"{W}lvlOverride")}
            nums[n.get(f"{W}numId")] = (val(n, f"{W}abstractNumId"), {k: int(val(o, f"{W}startOverride")) for k, o in over.items() if val(o, f"{W}startOverride")},
                                        {k: o.find(f"{W}lvl") for k, o in over.items() if o.find(f"{W}lvl") is not None})
    return styles, abstracts, nums


def abstract_of(nid: str, styles: dict, abstracts: dict, nums: dict) -> str | None:
    """num → 번호 정의 — 정의가 numStyleLink 로 스타일을 가리키면 그 스타일의 num 으로 따라감"""
    for _ in range(5):
        aid = nums.get(nid, (None,))[0]
        link = abstracts.get(aid, {}).get("link")
        if not link or link not in styles or not styles[link][1]:
            return aid
        nid = styles[link][1]
    return None


def para_num(p, styles: dict) -> tuple[str | None, int | None, list[str]]:
    """(numId, 단계, 스타일 사슬) — 문단 자기 값 → 스타일 사슬(basedOn)"""
    ppr = p.find(f"{W}pPr")
    nid, il, chain = val(ppr, f"{W}numPr/{W}numId"), val(ppr, f"{W}numPr/{W}ilvl"), []
    s = val(ppr, f"{W}pStyle")
    while s in styles and s not in chain and len(chain) < 10:
        chain.append(s)
        based, snid, sil = styles[s]
        nid, il, s = nid if nid is not None else snid, il if il is not None else sil, based
    return nid, (int(il) if il is not None else None), chain


def lvl_of(lvls: dict, over: dict, k: int):
    return over.get(k) if over.get(k) is not None else lvls.get(k)


def start_of(lv) -> int:
    return int(val(lv, f"{W}start", "1"))


def label(lvls: dict, over: dict, c: dict, il: int) -> str | None:
    """lvlText 의 %n 을 단계 셈으로 — 글머리표 · 모르는 꼴이면 None"""
    lv = lvl_of(lvls, over, il)
    text = val(lv, f"{W}lvlText")
    if lv is None or text is None or val(lv, f"{W}numFmt", "decimal") == "bullet":
        return None
    legal = lv.find(f"{W}isLgl") is not None and val(lv, f"{W}isLgl", "true") not in ("0", "false")
    out = text
    for k in sorted({int(x) for x in re.findall(r"%(\d)", text)}):
        lk = lvl_of(lvls, over, k - 1)
        fmt = FMT.get("decimal" if legal else val(lk, f"{W}numFmt", "decimal"))
        if fmt is None:
            return None
        out = out.replace(f"%{k}", fmt(c.get(k - 1, start_of(lk))))
    return out


def count(c: dict, lvls: dict, over: dict, il: int) -> None:
    """이 단계 셈 하나 올림 · 아래 단계는 lvlRestart 대로 다시(빠지면 위 단계가 나올 때마다)"""
    c[il] = c[il] + 1 if il in c else start_of(lvl_of(lvls, over, il))
    for k in [k for k in c if k > il]:
        r = val(lvl_of(lvls, over, k), f"{W}lvlRestart")
        if r is None or (int(r) != 0 and il < int(r)):
            del c[k]


def numbers(path: Path) -> dict[int, tuple[str, str]]:
    """원본 본문 문단 번호(docx_map 과 같은 셈 — 표 안 문단 뺌) → (워드가 보이는 번호, 문단 글) · 표 안 문단도 번호 셈에는 들어감"""
    z = zipfile.ZipFile(path)
    styles, abstracts, nums = definitions(z)
    body = etree.fromstring(z.read("word/document.xml"), SAFE).find(f"{W}body")
    if body is None:  # shortcut: Strict OOXML(다른 이름공간)은 안 셈 — 그런 워드가 실제로 들어오면 이름공간을 바꿔 읽기
        raise ValueError("본문 없음(Strict OOXML?)")
    counts, seen, out, n = {}, set(), {}, 0
    for p in body.iter(f"{W}p"):
        in_table = any(a.tag == f"{W}tbl" for a in p.iterancestors())
        n += not in_table
        nid, il, chain = para_num(p, styles)
        aid = abstract_of(nid, styles, abstracts, nums) if nid not in (None, "0") else None
        if aid not in abstracts:
            continue
        lvls, (_, starts, over) = abstracts[aid]["lvl"], nums[nid]
        if il is None:  # 단계가 없으면 번호 정의 단계에 걸린 스타일(pStyle)
            il = next((k for k, lv in lvls.items() if val(lv, f"{W}pStyle") in chain), 0)
        c = counts.setdefault(aid, {})  # 같은 번호 정의를 쓰는 num 끼리 이어 셈
        if nid not in seen:  # 다시 시작(startOverride)은 그 num 첫 문단의 단계부터 아래만(위 단계는 그대로 — R10 · Anexo VII 목차 번호로 맞춤)
            seen.add(nid)
            c.update({k: s - 1 for k, s in starts.items() if k >= il})
        count(c, lvls, over, il)
        got = label(lvls, over, c, il)
        if got and got.strip() and not in_table:
            out[n] = (got.strip(), docx_map.norm("".join(t.text or "" for t in p.iter(f"{W}t"))))
    return out


def key(s: str) -> str:
    return s.strip().rstrip(".").strip()


def fix(doc, path: Path) -> tuple[list[dict], str | None]:
    """(changes 「복구」 · kind 「워드 번호」, 못 읽은 까닭) — 문단 하나는 첫 요소만 · 손으로 친 번호 · 같은 번호는 그대로"""
    try:
        want = numbers(path)
    except (KeyError, ValueError, zipfile.BadZipFile, etree.XMLSyntaxError) as e:  # 원본을 못 읽으면 손대지 않음(지어내지 않음)
        return [], f"{type(e).__name__}: {str(e)[:120]}"
    link, done, changes = docx_map.safe_link(doc, path)["para"], set(), []
    for it, _ in doc.iterate_items():
        n = link.get(getattr(it, "self_ref", None))
        if n not in want or n in done:
            continue
        done.add(n)
        new, own = want[n]
        if own.startswith(docx_map.norm(key(new))):  # 원본 글에 번호를 손으로 쳤음
            continue
        if isinstance(it, ListItem):
            old = it.marker or ""
            if key(old) == key(new) and it.enumerated:
                continue
            it.marker, it.enumerated = new, True
        else:
            m, text = LEAD.match(it.text or ""), it.text or ""
            if m and (key(m.group(1)) == key(new) or own.startswith(docx_map.norm(m.group(1)))):
                continue  # 같은 번호 · 원본 글의 번호
            old, it.text = (m.group(1) if m else ""), f"{new} {text[m.end():] if m else text}"
        changes.append({"step": "복구", "kind": "워드 번호", "ref": it.self_ref, "before": old, "after": new, "text": (it.text or "")[:60]})
    return changes, None
