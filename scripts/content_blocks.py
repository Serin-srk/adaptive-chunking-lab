"""콘텐츠 분석(A1) — 문서 본문을 콘텐츠 블록 8종으로 나눈다 · 자르지 않음(방식 · 크기는 정책 A2 · A3) · 내부 기록 3-1.

입력: run.json 모양 {source_text, elements[{ref, label, text, at, level?}]} — 형식 · 언어 무관(파이프라인은 source_map.elements 로 만듦).
종류(kind): text 본문 문단 · heading 제목 · table 표(+ 캡션 · 각주) · clause 조항(조 하나 + 항 · 호) · figure 그림 · 차트(+ 캡션)
  · formula 수식 · list 이어진 목록 항목 · mixed 복합(조항 안에 표 · 그림 · 수식이 든 것 — 옆에 붙은 표 · 그림은 따로)
블록: parts(요소 번호 · 라벨 · 자리 · 조항 단계) · text(자리 글을 이음) · section · path(제목 경로) · prev · next(같은 절) · defines(수식 → 표 · 목록)
  · continues(쪽 넘어 이어진 표) · contains(복합 안 종류) · features(글자 · 토큰 · 표 행(머리 줄 포함) · 열 · 항목 · 항 수)
조항: 「제n조 · Article n · Section n · § n …」 은 문서 종류와 상관없이 · 번호 · 정의 덩어리는 조항식 문서(clause_doc)에서만

실행(확인): uv run python scripts/content_blocks.py <run.json …>  → 종류별 개수 · 자리 점검
"""
import json
import re
import sys
from collections import Counter

from layout_class import QUOTES, number_only, number_shape, reference

KINDS = ("text", "heading", "table", "clause", "figure", "formula", "list", "mixed")
FURNITURE = {"page_header", "page_footer"}
HEADS = {"section_header", "title"}
TABLES = {"table", "document_index"}
FIGURES = {"picture", "chart"}
CLAUSE_TEXT = {"text", "paragraph", "list_item"}
ARTICLE = re.compile(r"\s*(제\s*\d+\s*조(의\s*\d+)?|第\s*\d+\s*条|(Article|Artículo|Artigo|Articolo|Clause)\s+\d+(\.\d+)*|Art\.\s*\d+|§\s*\d+)", re.I)
SECTION = re.compile(r"\s*((Section|Rule|Regulation)\s+\d+(\.\d+)*|Sec\.\s*\d+)", re.I)  # 보고서 절 제목에도 쓰여 조항식 문서에서만 조 번호
_PAGE_END = re.compile(r"\s\d{1,4}\s*$")
_ARABIC = re.compile(r"\s*\(?(\d{1,3}(?:\.\d{1,3})*)[.)]?(?=\s|$)")
_CIRCLED = re.compile(r"\s*[①-⑳]")
_ROMAN = re.compile(r"\s*[IVXLC]{1,6}\.(?=\s)")
_LETTER = re.compile(r"\s*(\(\w{1,4}\)|\w[.)](?=\s))")
_TABLE_RULE = re.compile(r"^\|[\s:|-]+\|$")


def is_article(text: str, clause_doc: bool = False) -> bool:
    """조 번호(조항의 맨 윗단) — 「Section 2 describes」 처럼 문장 속 번호는 number_shape 가 뺌"""
    return bool(ARTICLE.match(text) or (clause_doc and SECTION.match(text))) and number_shape(text)


def toc(els: list[dict], heads: dict) -> dict:
    """목차 줄 빼기 — 다음 줄도 머리이고 이 줄은 번호뿐이거나 끝이 쪽 번호(「Artículo 1」 · 「I. Index 1」)"""
    return {i: v for i, v in heads.items() if not (i + 1 in heads and (number_only(els[i]["text"]) or _PAGE_END.search(els[i]["text"])))}


def level(text: str) -> int | None:
    """번호 모양의 단계 — 조 1 · 「1.2」 는 마디 수 · ① · (1) 2 · (a) · 가. 3 · 정의(따옴표 낱말) 2 · 각주 · 참고문헌 None"""
    if reference(text):
        return None
    if is_article(text, True) or _ROMAN.match(text):
        return 1
    if (m := _ARABIC.match(text)) and number_shape(text):
        return 2 if text.lstrip().startswith("(") else len(m.group(1).split("."))
    if _CIRCLED.match(text):
        return 2
    if _LETTER.match(text) and number_shape(text):
        return 3
    return 2 if (c := text.lstrip()[:1]) and c in QUOTES else None  # "" in QUOTES 는 참 — 빈 요소는 번호 없음


def clause_heads(els: list[dict], clause_doc: bool) -> dict[int, str]:
    """{요소 번호: 까닭} — 조 번호가 있으면 그것만 머리(다른 번호는 그 안 항 · 호) · 없으면 조항식 문서에서 가장 윗단 번호 · 번호도 없으면 소제목"""
    body = [(i, e) for i, e in enumerate(els) if e.get("at")]  # 본문 밖 글(워드 머리말의 날짜 「30 May 2019」)은 자리가 없음 — 번호로 읽혀 자리 없는 조항이 됐음(2026-12-30)
    strong = toc(els, {i: "조 번호" for i, e in body if e["label"] in HEADS | CLAUSE_TEXT and is_article(e["text"], clause_doc)})
    if strong or not clause_doc:
        return strong
    lv = {i: level(e["text"]) for i, e in body if e["label"] in {"section_header"} | CLAUSE_TEXT}
    lv = {i: v for i, v in lv.items() if v}
    if lv:
        top = min(lv.values())
        return toc(els, {i: "번호(조항식 문서)" for i, v in lv.items() if v == top})
    return {i: "소제목(조항식 문서)" for i, e in body if e["label"] == "section_header"}


def has_text(src: str, e: dict) -> bool:
    return bool(e.get("at")) and bool(src[e["at"][0]:e["at"][1]].strip())


def make(src: str, kind: str, items: list[dict], **extra) -> dict:
    parts = [{"ref": e["ref"], "label": e["label"], "at": e.get("at")} for e in items]
    at = [p["at"] for p in parts if p["at"]]
    return {"kind": kind, "parts": parts, "text": "\n\n".join(src[s:t] for s, t in at),
            "at": [at[0][0], at[-1][1]] if at else None, **extra}


def clause_end(els: list[dict], heads: dict, i: int) -> int:
    """조 하나의 끝(다음 머리 · 조항이 아닌 제목 앞) — 더 깊은 번호 제목(「1」 아래 「1.1 Definitions」)은 같은 조 안"""
    top, j = level(els[i]["text"]) or 1, i + 1
    while j < len(els) and j not in heads and (els[j]["label"] not in HEADS or (level(els[j]["text"]) or 0) > top):
        j += 1
    return j


def media_end(els: list[dict], i: int) -> int:
    """캡션 · 표 · 그림 묶음의 끝 — [캡션] 표 하나 또는 그림 하나 [캡션(앞 캡션이 없을 때)] [표 각주]
    옆에 붙은 다른 표 · 그림은 따로(캡션 없이 붙은 아이콘 · 차트를 복합으로 묶지 않음 — R26 실측)"""
    core = i + (els[i]["label"] == "caption")
    j = core + 1
    if els[i]["label"] != "caption" and j < len(els) and els[j]["label"] == "caption":
        j += 1
    while j < len(els) and els[j]["label"] == "footnote" and els[core]["label"] in TABLES:
        j += 1
    return j


def starts_media(els: list[dict], i: int) -> bool:
    lab = els[i]["label"]
    return lab in TABLES | FIGURES or (lab == "caption" and i + 1 < len(els) and els[i + 1]["label"] in TABLES | FIGURES)


def clause_block(src: str, items: list[dict], why: str) -> dict:
    inner = sorted({"table" if e["label"] in TABLES else "figure" if e["label"] in FIGURES else "formula"
                    for e in items[1:] if e["label"] in TABLES | FIGURES | {"formula"}})
    b = make(src, "mixed" if inner else "clause", items, number=items[0]["text"][:40], by=why, contains=["clause", *inner] if inner else [])
    for p, e in zip(b["parts"], items):
        p["level"] = level(e["text"]) if e["label"] in HEADS | CLAUSE_TEXT else None
    return b


def next_block(src: str, els: list[dict], heads: dict, i: int) -> tuple[dict | None, int]:
    """i 번째 요소에서 블록 하나와 다음 번호 — 글 · 그림 설명이 없는 요소는 (None, i+1)"""
    e = els[i]
    if i in heads:
        j = clause_end(els, heads, i)
        return clause_block(src, els[i:j], heads[i]), j
    if starts_media(els, i):
        j = media_end(els, i)
        items = [x for x in els[i:j] if has_text(src, x) or x["label"] in FIGURES]
        kind = "table" if any(x["label"] in TABLES for x in items) else "figure"
        return (make(src, kind, items) if any(has_text(src, x) for x in items) else None), j
    if not has_text(src, e):
        return None, i + 1
    if e["label"] in HEADS:
        return make(src, "heading", [e], level=e.get("level") or heading_level(e["text"])), i + 1
    if e["label"] == "list_item":
        j = i
        while j < len(els) and els[j]["label"] == "list_item" and j not in heads and has_text(src, els[j]):
            j += 1
        return make(src, "list", els[i:j]), j
    return make(src, "formula" if e["label"] == "formula" else "text", [e]), i + 1


def heading_level(text: str) -> int:
    m = _ARABIC.match(text)
    return len(m.group(1).split(".")) if m and number_shape(text) else 1


def features(b: dict, count=None) -> dict:
    f = {"chars": len(b["text"]), "elements": len(b["parts"])}
    if count:
        f["tokens"] = count(b["text"])
    if b["kind"] in ("table", "mixed") and any(p["label"] in TABLES for p in b["parts"]):
        rows = [ln.strip() for ln in b["text"].splitlines() if ln.strip().startswith("|")]
        f["rows"] = sum(not _TABLE_RULE.match(r) for r in rows)
        f["cols"] = max((r.count("|") - 1 for r in rows), default=0)
    if b["kind"] == "list":
        f["items"] = len(b["parts"])
    if b["kind"] in ("clause", "mixed") and "level" in b["parts"][0]:
        f["subparts"] = sum(1 for p in b["parts"][1:] if p.get("level"))
    return f


def first_row(text: str) -> str | None:
    return next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")), None)


def relate(blocks: list[dict], count=None) -> None:
    """id · 절 · 제목 경로 · 같은 절 앞뒤 · 수식 정의 · 이어진 표 · 특징"""
    path, section = [], None
    for i, b in enumerate(blocks):
        b["id"] = i
        if b["kind"] == "heading":
            path = [p for p in path if p[0] < b["level"]] + [(b["level"], b["text"].lstrip("# ").strip()[:80])]
            section = i
        b["section"], b["path"] = section, [t for _, t in path]
        b["features"] = features(b, count)
    for i, b in enumerate(blocks):
        same = lambda j: 0 <= j < len(blocks) and blocks[j]["section"] == b["section"]  # noqa: B023
        b["prev"], b["next"] = (i - 1 if same(i - 1) else None), (i + 1 if same(i + 1) else None)
        nxt = blocks[i + 1] if same(i + 1) else None
        b["defines"] = i + 1 if b["kind"] == "formula" and nxt and nxt["kind"] in ("table", "list") else None
        prev = blocks[i - 1] if i else None
        b["continues"] = (i - 1 if b["kind"] == "table" and prev and prev["kind"] == "table" and first_row(b["text"])
                          and first_row(b["text"]) == first_row(prev["text"]) else None)


def build(run: dict, clause_doc: bool = False, count=None) -> dict:
    """{blocks, skipped(글 없는 요소 번호), counts} — 쪽 머리 · 꼬리는 뺌"""
    src = run["source_text"]
    els = [e for e in run["elements"] if e["label"] not in FURNITURE]
    heads, blocks, skipped, i = clause_heads(els, clause_doc), [], [], 0
    while i < len(els):
        b, j = next_block(src, els, heads, i)
        if b:
            blocks.append(b)
        else:
            skipped += [e["ref"] for e in els[i:j]]
        i = j
    relate(blocks, count)
    return {"blocks": blocks, "skipped": skipped, "counts": dict(Counter(b["kind"] for b in blocks))}


def check(run: dict, built: dict) -> dict:
    """자리 점검 — 블록 글 == 원본 자리 글 · 글 있는 본문 요소가 블록 하나에만(빠짐 · 겹침 0)"""
    src = run["source_text"]
    seen = Counter(p["ref"] for b in built["blocks"] for p in b["parts"] if p["at"])
    body = [e["ref"] for e in run["elements"] if e["label"] not in FURNITURE and has_text(src, e)]
    text_ok = all(b["text"] == "\n\n".join(src[s:t] for s, t in (p["at"] for p in b["parts"] if p["at"])) for b in built["blocks"])
    return {"missing": [r for r in body if not seen[r]], "double": [r for r, n in seen.items() if n > 1], "text_ok": text_ok}


def main() -> None:
    for p in sys.argv[1:]:
        run = json.loads(open(p, encoding="utf-8").read())
        built = build(run)
        c = check(run, built)
        print(f"{run['meta'].get('name', p)[:40]} · {built['counts']} · 빠짐 {len(c['missing'])} · 겹침 {len(c['double'])} · 글 {c['text_ok']}")


if __name__ == "__main__":
    main()
