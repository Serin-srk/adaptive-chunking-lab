"""품질 점검표의 위치 · 메타 · 잘림 · 두 층 관계 · Fallback 항목(⑦~⑩) — quality.py 가 불러 씀(내부 기록)."""
import hashlib
from collections import defaultdict
from pathlib import Path

import ai_breaker
from source_map import doc_items
from quality import FAIL, PASS, UNKNOWN, NA, WARN, flat, item

MODEL_LIMIT, SPECIAL = 8192, 2  # BGE-M3 입력 한도 · <s></s>
ROLE_KEY = {"스캔": "scans", "수식": "formulas", "그림": "pictures", "분류": "classify", "분류 디시젼": "classify"}  # 품질 이유 글의 자리 이름


def mapping_check(run: dict, doc, rows: list[dict], meta: dict) -> dict:
    """⑦ 위치 · 메타 — refs 있음 · at 글 = 청크 본문 · labels · pages · doc_id"""
    info = {e["ref"]: e for e in run["elements"]}
    pages = {it.self_ref: {p.page_no for p in getattr(it, "prov", [])} for it in doc_items(doc)}
    src, bad, unknown = run["source_text"], defaultdict(list), []
    for r in rows:
        if any(ref not in info for ref in r["refs"]):
            bad["refs"].append(r["id"])
        if r.get("at") and flat(src[r["at"][0]:r["at"][1]]) not in flat(r["embed"]):
            bad["at"].append(r["id"])
        if r.get("labels") is not None and r["labels"] != sorted({info[x]["label"] for x in r["refs"] if x in info}):
            bad["labels"].append(r["id"])
        if not meta.get("pages_from") and r["pages"] != sorted(set().union(*(pages.get(x, set()) for x in r["refs"]))):
            bad["pages"].append(r["id"])
    unknown += ["pages(워드 + 짝 PDF 에서 빌린 쪽)"] if meta.get("pages_from") else []
    source = Path(meta["source"])
    if source.is_file():
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        bad["doc_id"] += [r["id"] for r in rows if r.get("doc_id") != digest][:5]
    else:
        unknown.append("doc_id(원본 파일 없음)")
    bad = {k: v[:20] for k, v in bad.items() if v}
    return item(FAIL if bad else UNKNOWN if unknown else PASS, wrong=bad, unknown=unknown,
                unlocated_chunks=sum(not r.get("at") for r in rows))


def truncation_check(rows: list[dict]) -> dict:
    """⑧ 임베딩 입력 잘림 — BGE-M3 한도(특수 토큰 포함)를 넘는 청크"""
    over = [r["id"] for r in rows if r["tokens"] + SPECIAL > MODEL_LIMIT]
    return item(FAIL if over else PASS, over=over[:20], max_tokens=max((r["tokens"] for r in rows), default=0))


def layer_check(rows: list[dict], units: list[dict] | None, meta: dict) -> dict:
    """⑨ 두 층 관계 — 조각 ↔ 단위 짝 · refs 포함 · 조각 번호 이어짐 · prev/next 같은 절 이웃 · defines 바로 다음"""
    if (meta.get("expand") or {}).get("assemble") != "layered":
        return item(NA)
    if units is None:
        return item(FAIL, why="두 층인데 단위 파일이 없음")
    bad = defaultdict(list)
    for u in units:
        ps = u["pieces"]
        if not ps or ps != list(range(ps[0], ps[0] + len(ps))):
            bad["pieces"].append(u["id"])
        for j in ps:
            if j >= len(rows) or rows[j].get("unit") != u["id"] or not set(rows[j]["refs"]) <= set(u["refs"]):
                bad["piece_unit"].append(j)
        for side, step in (("prev", -1), ("next", 1)):
            k = u["links"][side]
            if k is not None and (k != u["id"] + step or units[k]["section"] != u["section"]):
                bad[side].append(u["id"])
        if u["links"]["defines"] not in (None, u["id"] + 1):
            bad["defines"].append(u["id"])
    if sorted(j for u in units for j in u["pieces"]) != list(range(len(rows))):
        bad["cover"].append("조각과 단위의 짝이 하나씩이 아님")
    return item(FAIL if bad else PASS, units=len(units), pieces=len(rows), wrong={k: v[:20] for k, v in bad.items()})


def fallback_check(meta: dict) -> dict:
    """⑩ Fallback · 실패 원인 — 방식 대체 · AI 단계 실패 · 읽기 점검 경고"""
    sel = meta.get("selection") or {}
    ai = {k: (meta.get(k) or {}).get("실패", 0) + (meta.get(k) or {}).get("못 읽은 칸", 0) for k in ("scans", "formulas", "pictures")}
    usage = meta.get("ai_usage") or {}
    missed = ai_breaker.without_ai(usage)  # 분류 투표는 meta 칸이 없어 사용량에서(끝 줄 · batch 가 세는 것과 같은 곳 — R3 #1)
    ai["classify"] = sum(missed.get(r, 0) - ((usage.get(r) or {}).get("no_key") or 0) for r in ("분류", "분류 디시젼"))
    keyless = sorted({ROLE_KEY.get(r, r) for r, u in usage.items() if u.get("no_key")})  # AI 를 켰는데 키가 없어 건너뛴 단계(R4 #10)
    reasons = ([sel["why"]] if sel.get("fallback") else []) + [f"{k} AI 실패 {v}" for k, v in ai.items() if v] + [f"{k} AI 키 없음" for k in keyless] \
        + list(meta.get("read_check") or [])
    return item(WARN if reasons else PASS, fallback=bool(sel.get("fallback")), reasons=reasons)
