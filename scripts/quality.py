"""품질 점검표(조각 C · 내부 기록) — 파이프라인 결과의 문서 하나를 10항목으로 잰다.

실행: uv run python scripts/quality.py <결과 폴더> [--again]  → 문서마다 <이름>.quality.json + 폴더의 quality_summary.json · 표
(파이프라인은 문서를 쓸 때마다 스스로 부른다.) 판정 칸: 통과 · 경고 · 실패 · 확인 불가 · 해당 없음 · 값 — 확인 불가 · 값은 통과로 세지 않는다.
파싱 누락(원본 → Docling)과 청킹 누락(Docling → 청크)을 따로 잰다. 재료는 결과 폴더(chunks · meta · docling.json · units)와 원본 파일뿐.
"""
import argparse
import html
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from docling_core.types.doc import DoclingDocument

import layered
import source_text
import strategies as strat
from source_map import all_items, doc_items, elements as doc_elements  # all_items 는 quality.all_items 로도 부름
from metrics import item_text

PASS, WARN, FAIL, UNKNOWN, NA, VALUE = "통과", "경고", "실패", "확인 불가", "해당 없음", "값"
FURNITURE, HEADS, TEXTLIKE = {"page_header", "page_footer"}, {"section_header", "title"}, {"text", "list_item", "paragraph"}
TABLES, NEAR = {"table", "document_index"}, {"text", "list_item", "table"}
CHAR_OK, NUM_OK, CHAR_WARN, COVER_OK = 0.98, 0.99, 0.90, 0.99   # 가정(내부 기록) — 결과 보기 전에 정함
SCAN_CHARS = 20  # 스캔 쪽 기준(scan_read 와 같음)
UNIT = re.compile(r"\d[\d,.]*\s*(%|[A-Za-z$€£¥₩]+|[가-힣]+)")
MD_LINK, MD_ESCAPE = re.compile(r"\[([^\]]*)\]\([^)]*\)"), re.compile(r"\\([\\`*_{}\[\]()#+\-.!|])")
flat = lambda t: "".join(MD_ESCAPE.sub(r"\1", MD_LINK.sub(r"\1", html.unescape(t or ""))).replace("*", "").replace("`", "").split())
# ↑ 청크 Markdown 의 [글](주소) · \_ 탈출 · &amp; · 굵게(**) · `코드` 는 원래 글과 같은 글로 봄
key = lambda t: "".join(ch for ch in flat(t) if ch.isalnum())  # 표 칸 · 그림 글 대조용 — 청크가 칸 안 목록을 「 - 」로 잇는 것 등 문장부호는 무시
flat_words = lambda t: " ".join(re.findall(r"\w+", MD_LINK.sub(r"\1", html.unescape(norm(t))).lower()))  # 여러 조각에 나뉜 그림 글 — 낱말 단위
norm = lambda t: unicodedata.normalize("NFKC", t or "")
alnum = lambda t: Counter(ch for ch in norm(t) if ch.isalnum())
numbers = lambda t: Counter(re.findall(r"\d+", norm(t)))


def item(status: str, **values) -> dict:
    return {"status": status, **values}


def share(kept: int, total: int) -> float | None:
    return round(kept / total, 4) if total else None


def recall(have: Counter, want: Counter) -> float | None:
    total = sum(want.values())
    return round(sum(min(n, have[c]) for c, n in want.items()) / total, 4) if total else None


def jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def load(folder: Path, stem: str) -> tuple[dict, list[dict], list[dict] | None, DoclingDocument | None]:
    meta = json.loads((folder / f"{stem}.meta.json").read_text(encoding="utf-8"))
    units = folder / f"{stem}.units.jsonl"
    saved = folder / (meta.get("docling_json") or f"{stem}.docling.json")
    doc = DoclingDocument.model_validate(json.loads(saved.read_text(encoding="utf-8"))) if meta.get("docling_json") and saved.is_file() else None
    return meta, jsonl(folder / f"{stem}.chunks.jsonl"), jsonl(units) if units.is_file() else None, doc


def parse_check(meta: dict, doc) -> dict:
    """① 파싱 누락 — 원본 글(PDF 글자층 · md/txt 파일)과 Docling 요소 글을 문자 · 숫자 개수로"""
    if doc is None:
        return item(FAIL, why=(meta.get("selection") or {}).get("why", "변환한 문서 없음"))
    src = Path(meta["source"])
    if not src.is_file():
        return item(UNKNOWN, why=f"원본 파일 없음: {src}")
    got, scan = " ".join(f"{getattr(it, 'marker', '') or ''} {item_text(it) or ''}" for it in all_items(doc)), []  # 목록 번호(1. 2.)는 marker 에 따로
    if src.suffix.lower() == ".pdf":
        import pypdfium2
        pdf = pypdfium2.PdfDocument(src)
        try:
            pages = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
        finally:
            pdf.close()
        scan = [i + 1 for i, t in enumerate(pages) if len(t.strip()) < SCAN_CHARS]
        want = " ".join(t for t in pages if len(t.strip()) >= SCAN_CHARS)
    elif src.suffix.lower() in {".md", ".txt"}:
        want = src.read_text(encoding="utf-8", errors="replace")
    else:  # 워드 · PPT · HTML 은 원본 글을 따로 읽음(V 앞 보완) · 그 밖은 길이 없음
        return office_check(src, got) if src.suffix.lower() in source_text.SUFFIXES else \
            item(UNKNOWN, why=f"{src.suffix} 는 원본 글을 따로 읽는 길이 없음 — 읽기 점검 경고만 봄", read_check=meta.get("read_check", []))
    if not want.strip():
        return item(UNKNOWN, why="글자층이 없음(모든 쪽 스캔) — OCR · AI 글은 ai_check 로 숫자 대조", scan_pages=scan)
    chars, nums = recall(alnum(got), alnum(want)), recall(numbers(got), numbers(want))
    lost = sorted((numbers(want) - numbers(got)).elements())[:10]
    status = PASS if chars >= CHAR_OK and (nums is None or nums >= NUM_OK) else WARN if chars >= CHAR_WARN else FAIL
    return item(status, chars=chars, numbers=nums, lost_numbers=lost, scan_pages=scan,
                note="글자층 없는 쪽은 대조하지 못함(확인 불가로 셈)" if scan else None)


def office_check(src: Path, got: str) -> dict:
    """워드 · PPT · HTML: 원본 글(source_text)과 PDF 와 같은 문턱 · 빠진 자리 · 대조 못 하는 것은 unread(미검증) · 못 열면 확인 불가"""
    try:
        units, unread, want = source_text.read(src)
    except Exception as e:  # Strict OOXML · 깨진 파일 — 원본 쪽을 못 읽으면 판단하지 않음
        return item(UNKNOWN, why=f"원본을 못 읽음: {type(e).__name__}: {str(e)[:120]}")
    if not want.strip():
        return item(UNKNOWN, why="원본에서 읽은 글이 없음(그림 · 개체뿐일 수 있음)", unread=unread)
    (chars, lost), (nums, lost_nums) = (recall(alnum(got), alnum(want)), source_text.missing(units, got)), source_text.numbers_kept(want, got)
    status = PASS if chars >= CHAR_OK and (nums is None or nums >= NUM_OK) else WARN if chars >= CHAR_WARN else FAIL
    return item(status, chars=chars, numbers=nums, lost_numbers=lost_nums[:10],
                lost_units=len(lost), lost_where=lost[:20], units=len(units), unread=unread, note="그림 · 차트 · 개체 · 수식 · 머리말 · 꼬리말 · 각주는 대조 안 함(미검증)")


def holders(rows: list[dict]) -> dict[str, set[int]]:
    out = defaultdict(set)
    for i, r in enumerate(rows):
        for ref in r["refs"]:
            out[ref].add(i)
    return out


def body(run: dict) -> list[dict]:
    return [e for e in run["elements"] if e["layer"] == "body" and e["label"] not in FURNITURE and (e["text"] or "").strip()]


def chunk_check(run: dict, rows: list[dict], meta: dict) -> dict:
    """② 청킹 누락 · 중복 — 어느 청크에도 없는 본문 요소(종류별) · 글자 덮는 몫 · 같은 글 청크 · 겹침"""
    els, used = body(run), {r for row in rows for r in row["refs"]}
    texts = [flat(r["embed"] + r["send"] + " ".join(r.get("headings") or [])) for r in rows]  # 제목은 headings 메타에만 있어도 남은 것
    by_text = [e for e in els if e["ref"] not in used and any(flat(e["text"]) in t for t in texts)]  # Docling 청커는 제목 · 표 칸 글을 refs 없이 글로 넣음
    lost = [e for e in els if e["ref"] not in used and e not in by_text]
    located = [r for r in rows if r.get("at")]
    cover = (meta.get("coverage") or {}).get("pieces")
    if cover is None:
        cover = round(layered.coverage(run["source_text"], run["elements"], [{"spans": [[None, *r["at"]]]} for r in located]), 4)
    union = sum(e - s for s, e in layered.merged([tuple(r["at"]) for r in located]))
    dup = sum(n - 1 for n in Counter((tuple(r["at"]) if r.get("at") else (r["embed"], *r["refs"])) for r in rows).values() if n > 1)  # 같은 자리 · 같은 요소의 같은 글
    unlocated = len(rows) - len(located)
    kept = recall(alnum(" ".join(r["embed"] + " " + r["send"] for r in rows)), alnum(run["source_text"]))  # 자리와 상관없이 글자가 남았나
    shifted = not lost and cover < COVER_OK and (kept or 0) >= COVER_OK  # 글은 남고 자리만 빔 = 반복 글에서 자리(at)가 어긋남(source_map.locate)
    status = FAIL if lost else PASS if cover >= COVER_OK else WARN if shifted else UNKNOWN if unlocated else FAIL
    if status == PASS and dup:
        status = WARN
    return item(status, lost=len(lost), lost_by_label=dict(Counter(e["label"] for e in lost)), lost_refs=[e["ref"] for e in lost[:20]], kept_by_text_only=len(by_text),
                same_text_elsewhere=sum(n - 1 for n in Counter(r["embed"] for r in rows).values() if n > 1) - dup,
                elements_by_label=dict(Counter(e["label"] for e in els)), char_cover=cover, unlocated_chunks=unlocated,
                duplicate_chunks=dup, overlap=round(sum(r["at"][1] - r["at"][0] for r in located) / union - 1, 4) if union else None,
                text_kept=kept, shifted=shifted,
                why="자리를 못 찾은 청크가 있어 글자 몫을 다 못 잼" if status == UNKNOWN else "글은 남았으나 자리(at)가 반복 글에서 어긋난 것으로 보임" if shifted else None)


def structure_values(run: dict, rows: list[dict]) -> dict:
    """③ 구조 — 제목 → 다음 본문이 든 청크에 그 제목 · 통째로 든 문단 · 조항 머리와 다음 요소가 같은 청크"""
    els, held = body(run), holders(rows)
    spans = [tuple(r["at"]) for r in rows if r.get("at")]
    n = defaultdict(int)
    for i, e in enumerate(els):
        nxt = next((x for x in els[i + 1:] if x["label"] not in HEADS), None)
        if e["label"] in HEADS and nxt:
            n["heading"] += 1
            n["heading_kept"] += any(e["text"].strip("# ") in (rows[j].get("headings") or []) or flat(e["text"].strip("# ")) in flat(rows[j].get("embed") or rows[j].get("text"))
                                     for j in held[nxt["ref"]])
        if e["label"] in TEXTLIKE:
            n["paragraph"] += 1
            n["paragraph_whole"] += (any(s <= e["at"][0] and e["at"][1] <= t for s, t in spans) if e.get("at") and spans else len(held[e["ref"]]) == 1)
        if strat.CLAUSE.match(e["text"]) and i + 1 < len(els):
            n["clause"] += 1
            n["clause_kept"] += bool(held[e["ref"]] & held[els[i + 1]["ref"]])
    return {k: share(n[f"{k}_{w}"], n[k]) for k, w in (("heading", "kept"), ("paragraph", "whole"), ("clause", "kept"))} | {"counts": dict(n)}


def table_check(doc, rows: list[dict]) -> dict:
    """④ 표 — 칸 글 · 머리 칸 · 숫자 · 단위 칸 · 행 통째(그 표를 가리키는 청크 글 · 공백 무시)"""
    if not doc.tables:
        return item(NA)
    n, lost, split, astray = defaultdict(int), [], [], []
    everything = "".join(key(r["send"]) for r in rows)
    for t in doc.tables:
        mine = [key(r["embed"] + r["send"]) for r in rows if t.self_ref in r["refs"]]
        joined = "".join(key(r["send"]) for r in rows if t.self_ref in r["refs"])  # 이어 붙이기는 제목을 안 붙인 글(send)로
        cells = [c for c in t.data.table_cells if c.text.strip()]
        head = [key(c.text) for c in cells if c.column_header]
        for c in cells:
            ok = any(key(c.text) in m for m in mine)
            n["cells"], n["cells_kept"] = n["cells"] + 1, n["cells_kept"] + ok
            split += [] if ok or key(c.text) not in joined else [f"{t.self_ref}: {c.text[:40]}"]  # 조각 경계에서 갈림(글은 남음)
            for kind, hit in (("number", re.search(r"\d", c.text)), ("unit", UNIT.search(c.text)), ("header", c.column_header)):
                n[kind] += bool(hit)
                n[f"{kind}_kept"] += bool(hit) and ok
            gone = not ok and key(c.text) not in joined
            astray += [f"{t.self_ref}: {c.text[:40]}"] if gone and key(c.text) in everything else []  # 다른 요소를 가리키는 조각에 있음(refs 어긋남)
            lost += [f"{t.self_ref}: {c.text[:40]}"] if gone and key(c.text) not in everything else []
        rows_of = defaultdict(list)
        for c in cells:
            rows_of[c.start_row_offset_idx].append(key(c.text))
        n["rows"] += len(rows_of)
        n["rows_whole"] += sum(any(all(x in m for x in cs) for m in mine) for cs in rows_of.values())
        n["chunks"] += len(mine) if head else 0  # 머리 칸이 있는 표의 조각만 셈
        n["chunks_with_header"] += sum(all(h in m for h in head) for m in mine) if head else 0
    status = FAIL if lost else WARN if split or astray or n["chunks_with_header"] < n["chunks"] else PASS
    return item(status, tables=len(doc.tables), lost=lost[:20], split_cells=len(split), split=split[:10], astray=astray[:10], counts=dict(n),
                **{k: share(n[f"{k}_kept" if k != "rows" else "rows_whole"], n[k]) for k in ("cells", "header", "number", "unit", "rows")},
                header_in_chunks=share(n["chunks_with_header"], n["chunks"]))


def formula_values(run: dict, rows: list[dict], units: list[dict] | None) -> dict:
    """⑤ 수식 — 앞 · 뒤 설명 요소와 같은 청크 · 두 층 「정의」 연결"""
    els, held, n = body(run), holders(rows), defaultdict(int)
    for i, e in enumerate(els):
        if e["label"] != "formula":
            continue
        n["formulas"] += 1
        for side, near in (("next", els[i + 1:i + 2]), ("prev", els[max(0, i - 1):i])):
            if near and near[0]["label"] in NEAR:
                n[side] += 1
                n[f"{side}_kept"] += bool(held[e["ref"]] & held[near[0]["ref"]])
    if not n["formulas"]:
        return item(NA)
    defines = sum(u["links"]["defines"] is not None for u in units) if units else None
    return item(VALUE, formulas=n["formulas"], next_kept=share(n["next_kept"], n["next"]), prev_kept=share(n["prev_kept"], n["prev"]),
                defines_links=defines, counts=dict(n))


def picture_check(doc, rows: list[dict]) -> dict:
    """⑥ 그림 · 차트 · 캡션 — 캡션과 같은 청크 · 그림 설명이 청크 글에 있음"""
    if not doc.pictures:
        return item(NA)
    held, texts, n, lost = holders(rows), [key(r["embed"] + r["send"]) for r in rows], defaultdict(int), []
    for p in doc.pictures:
        n["pictures"] += 1
        for cap in p.captions:
            n["captions"] += 1
            n["captions_kept"] += bool(held[p.self_ref] & held[cap.cref])
        desc = p.meta.description.text if p.meta and p.meta.description else ""
        if desc.strip():
            n["described"] += 1
            whole = any(key(desc) in t for t in texts)
            mine = sorted(held[p.self_ref])
            near = " ".join(flat_words(rows[j]["embed"] + " " + rows[j]["send"]) for j in mine)
            spread = not whole and (key(desc) in "".join(key(rows[j]["send"]) for j in mine)  # 이어 붙이면 있음(단어 중간에서 잘림)
                                    or recall(Counter(near.split()), Counter(flat_words(desc).split())) >= COVER_OK)  # 겹쳐 나뉨 — 낱말이 다 남았나
            n["described_kept"], n["described_split"] = n["described_kept"] + whole, n["described_split"] + spread  # 여러 조각에 나뉨(글은 남음)
            lost += [] if whole or spread else [p.self_ref]
    return item(FAIL if lost else VALUE, lost_descriptions=lost, caption_kept=share(n["captions_kept"], n["captions"]),
                description_kept=share(n["described_kept"], n["described"]), counts=dict(n))


def check(folder: Path, stem: str) -> dict:
    """문서 하나 → <이름>.quality.json"""
    meta, rows, units, doc = load(folder, stem)
    items = {"파싱 누락": parse_check(meta, doc)}
    if doc is None:  # 글만 뽑은 판: 요소 · 위치가 없어 대부분 못 잼
        items |= {k: item(UNKNOWN, why="변환한 문서 없음(글만 뽑음)") for k in ("청킹 누락 · 중복", "구조", "표", "수식", "그림 · 캡션", "위치 · 메타")}
    else:
        run = {"source_text": strat.source_text(doc)[0], "elements": doc_elements(doc)}
        body = folder / (meta.get("source_text") or "")
        drift = meta.get("source_text") is not None and body.is_file() and body.read_text(encoding="utf-8") != run["source_text"]
        structure = {"chunks": structure_values(run, rows)} | ({"units": structure_values(run, units)} if units else {})
        items |= {"청킹 누락 · 중복": chunk_check(run, rows, meta), "구조": item(VALUE, **structure), "표": table_check(doc, rows),
                  "수식": formula_values(run, rows, units), "그림 · 캡션": picture_check(doc, rows)}
        if items["표"].get("lost") and (drift or not meta.get("source_text")):  # 다시 만든 본문 글이 자를 때와 다르면(또는 못 대 보면) 빠졌는지 못 가림
            items["표"] |= {"status": UNKNOWN, "why": "저장한 문서를 다시 읽은 본문 글이 자를 때와 달라 칸이 빠졌는지 못 가림"}
    import quality_meta as qm  # ⑦~⑩ 은 갈래 파일(이 파일을 불러 쓰므로 늦게)
    if doc is not None:
        items["위치 · 메타"] = qm.mapping_check(run, doc, rows, meta)
        if drift and items["위치 · 메타"]["status"] == PASS:
            items["위치 · 메타"] |= {"status": WARN, "why": "저장한 문서를 다시 읽으면 본문 글이 자를 때와 달라짐(OCR 표의 겹친 칸 등) — 자리 되짚기 오차 가능"}
        if items["청킹 누락 · 중복"]["shifted"] and items["위치 · 메타"]["status"] == PASS:  # 자리 글은 맞아도 어느 반복 자리인지 못 가림
            items["위치 · 메타"] |= {"status": WARN, "why": "반복 글에서 자리(at · refs · pages)가 어긋난 것으로 보임 — source_map.locate"}
    items |= {"임베딩 잘림": qm.truncation_check(rows), "두 층 관계": qm.layer_check(rows, units, meta), "Fallback": qm.fallback_check(meta)}
    report = {"doc": stem, "method": meta.get("method"), "chunks": len(rows), "items": items,
              "summary": dict(Counter(v["status"] for v in items.values()))}
    (folder / f"{stem}.quality.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def line(report: dict) -> str:
    from messages import t, word
    bad = [f"{word(k)} {word(v['status'])}" for k, v in report["items"].items() if v["status"] in (FAIL, WARN, UNKNOWN)]
    return t("q_line", doc=report["doc"][:40], method=report["method"], items=" · ".join(bad) if bad else t("q_ok"))


def main() -> None:
    ap = argparse.ArgumentParser(description="결과 폴더의 문서마다 품질 점검표")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--again", action="store_true", help="이미 있는 quality.json 도 다시")
    a = ap.parse_args()
    reports = []
    for m in sorted(a.folder.rglob("*.meta.json")):
        stem, saved = m.name.removesuffix(".meta.json"), m.with_name(m.name.replace(".meta.json", ".quality.json"))
        if not m.with_name(f"{stem}.chunks.jsonl").is_file():
            continue
        reports.append(json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() and not a.again else check(m.parent, stem))
        print(line(reports[-1]))
    table = {r["doc"]: {k: v["status"] for k, v in r["items"].items()} for r in reports}
    (a.folder / "quality_summary.json").write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
