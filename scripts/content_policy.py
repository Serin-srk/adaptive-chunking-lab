"""블록 정책 엔진(A2) — 콘텐츠 블록(content_blocks)마다 자르기 · 구조 층 크기 · 검색 층 크기 · 규칙을 정하고 자른다 · plan.md 3절 · 3-2.

정책 판(POLICIES):
- layered-v1 — 지금 두 층(layered@128 · 장부 K3 검증 완료)을 표로 옮긴 것. 모든 종류가 「layered」 자르기 하나로 가므로 **출력이 지금과 조각까지 같음**
  (회귀: tests/test_content_policy.py · scripts/layered_regress.py). 크기는 두 층 코드의 상수 그대로 — 글 단위 256 · 조각 128 / 표 = 표 하나 · 행 묶음 512 /
  수식 + 설명 384 통째 · 조항 · 목록 · 그림 · 제목 · 복합은 지금 글 규칙(조항만 따로 다루는 것은 adaptive · A3)
- adaptive-v1 — 콘텐츠별 방식 · 크기(A3 · `chunk_rules.py` · 장부 K11 ~ K17 후보) · 선택 모드 `--method adaptive@v1` 로만(자동 적용 안 함)
엔진: 블록 → 정책 줄 → 자름(정책 판마다 자르기 하나 · adaptive 는 그 안에서 블록 종류별 규칙)
      → 조각 · 단위마다 blocks(블록 번호) · content_kind · unit_size · piece_size · rule 을 붙임(요소 번호로 블록을 찾음)
unit_size None = 구조 단위가 블록 통째(표 하나)
블록 결정 기록(A5 · decisions): 블록마다 고른 규칙 · 장부 상태 · 크기 · 단위 · 다시 자름 · 출처(정책 · 사용자 정책 파일 content) → 파이프라인이 <이름>.blocks.jsonl 로
사용자 지정(content = {종류: text | fixed@256})은 adaptive-v1 에서만 따름 · layered-v1(기본)은 출력을 바꾸지 않으려고 따르지 않고 「안 따름」으로 기록
"""
from collections import Counter

import block_check
import chunk_rules
import content_blocks
import layered
import mixed
import rules
import structured

MARKS = ("blocks", "content_kind", "unit_size", "piece_size", "rule")  # 조각 · 단위에 붙이는 칸(청크 줄 · units 에 그대로)
FIRST = ("formula", "table", "mixed", "clause", "figure", "list", "text", "heading")  # 한 조각에 여러 종류면 이 순서
TEXT_ROW = {"cutter": "layered", "unit": structured.TEXT, "piece": layered.PIECE, "rule": "K3"}
LAYERED_V1 = {
    "text": TEXT_ROW, "heading": TEXT_ROW, "figure": TEXT_ROW, "mixed": TEXT_ROW,
    "list": TEXT_ROW | {"rule": "K7"}, "clause": TEXT_ROW | {"rule": "K7"},
    "table": {"cutter": "layered", "unit": None, "piece": mixed.TABLE_SIZE, "rule": "K5"},
    "formula": {"cutter": "layered", "unit": structured.FORMULA, "piece": structured.FORMULA, "rule": "K6"},
}
ADAPTIVE_V1 = {  # 크기는 상한 · 기본값 — 블록마다 고른 실제 크기는 chunk_rules 가 단위 · 조각에 적음
    "text": {"cutter": "adaptive", "unit": chunk_rules.TEXT_UNIT, "piece": chunk_rules.SMALL, "rule": "K11"},
    "heading": {"cutter": "adaptive", "unit": chunk_rules.TEXT_UNIT, "piece": chunk_rules.SMALL, "rule": "K11"},
    "clause": {"cutter": "adaptive", "unit": chunk_rules.CLAUSE_UNIT, "piece": chunk_rules.CLAUSE_PIECE, "rule": "K12"},
    "list": {"cutter": "adaptive", "unit": chunk_rules.LIST_UNIT, "piece": chunk_rules.LIST_PIECE, "rule": "K13"},
    "table": {"cutter": "adaptive", "unit": None, "piece": chunk_rules.TABLE_WHOLE, "rule": "K14"},
    "figure": {"cutter": "adaptive", "unit": chunk_rules.FIGURE_PIECE, "piece": chunk_rules.FIGURE_PIECE, "rule": "K15"},
    "formula": {"cutter": "adaptive", "unit": chunk_rules.FORMULA_UNIT, "piece": chunk_rules.FORMULA_UNIT, "rule": "K16"},
    "mixed": {"cutter": "adaptive", "unit": chunk_rules.CLAUSE_UNIT, "piece": chunk_rules.CLAUSE_PIECE, "rule": "K17"},
}
POLICIES = {"layered-v1": {"status": "검증 완료", "why": "V-F Router(두 층) − 고정 256 +9.8%p(2026-11-30)", "rows": LAYERED_V1, "rechunk": False},  # 기본값 — 검사 · 기록만(출력 그대로)
            "adaptive-v1": {"status": "검증 완료", "why": "콘텐츠별 방식 · 크기(A3) — A7 새 묶음 적응형 − 두 층 +3.8%p [+1.0, +7.5] 손해 없음(2026-12-02) · 선택 모드(--method adaptive@v1)로만 · 기본은 사용자 결정", "rows": ADAPTIVE_V1, "rechunk": True}}
CUTTERS = {"layered": lambda run, tools, blocks, over: layered.build(run, *tools), "adaptive": chunk_rules.build}
RECUT = ("K19", "F3")
REPEAT, SHORT = 3, 32  # 문서 안 같은 글 3번 이상 · 32토큰 미만 = 쪽 머리 · 로고처럼 반복되는 글(A7 진단 R26 · R2C3)


def repeated(out: dict) -> None:
    """반복 글만 든 단위에 repeat — 조립(layered.assembler)이 같은 절 이웃으로 넓히지 않음(지우지는 않음 · 정보 누락 없음). adaptive 만"""
    same = Counter(p["text"].strip() for p in out["pieces"])
    for u in out["units"]:
        ps = [out["pieces"][j] for j in u["pieces"]]
        if ps and all(same[p["text"].strip()] >= REPEAT and p["tokens"] < SHORT for p in ps):
            u["repeat"] = True


def mark(items: list[dict], owner: dict[str, int], blocks: list[dict], rows: dict) -> None:
    """조각 · 단위에 블록 · 종류 · 크기 · 규칙 — 종류는 든 블록 중 FIRST 순서로 앞선 것(수식 묶음의 앞 글 · 표 캡션보다 수식 · 표)"""
    for it in items:
        ids = sorted({owner[r] for r in it.get("refs") or [] if r in owner})
        kinds = [blocks[i]["kind"] for i in ids]
        kind = next((k for k in FIRST if k in kinds), "text")
        row = rows[kind]
        it |= dict(zip(MARKS, (ids, kind, it.get("unit_size", row["unit"]), it.get("piece_size", row["piece"]), it.get("rule", row["rule"]))))  # adaptive 는 고른 크기 · 규칙이 이미 있음


def decisions(blocks: list[dict], out: dict, policy: str, over: dict) -> list[dict]:
    """블록마다 무엇을 왜 — 고른 규칙(장부 상태) · 크기 · 단위 · 조각 수 · 다시 자름 · 출처"""
    got, units = {b["id"]: [] for b in blocks}, {b["id"]: [] for b in blocks}
    for p in out["pieces"]:
        for i in p["blocks"]:
            got[i].append(p)
    for ui, u in enumerate(out["units"]):
        for i in u["blocks"]:
            units[i].append(ui)
    return [{"block": b["id"], "kind": b["kind"], "refs": [x["ref"] for x in b["parts"]], "section": b["section"], "path": b.get("path"), "features": b.get("features"),
             "policy": policy, "source": f"사용자 정책 파일 content({over[b['kind']]})" if b["kind"] in over else f"정책 {policy}",
             "rules": [{"rule": r, "status": rules.BY_ID[r]["status"] if r in rules.BY_ID else "장부 밖(사용자 지정)"} for r in sorted({p["rule"] for p in got[b["id"]]})],
             "unit_size": sorted({p["unit_size"] for p in got[b["id"]]}, key=str), "piece_size": sorted({p["piece_size"] for p in got[b["id"]]}, key=str),
             "units": units[b["id"]], "pieces": len(got[b["id"]]), "rechunked": any(p["rule"] in RECUT for p in got[b["id"]])} for b in blocks]


def cut(run: dict, policy: str, tools, clause_doc: bool = False, content: dict | None = None) -> dict:
    """{units, pieces, content, blocks} — units · pieces 는 layered.build 와 같은 모양 + 블록 표시 · content 는 정책 · 블록 요약 · blocks 는 블록 결정 기록
    content = 정책 파일의 종류별 사용자 지정(adaptive-v1 만 따름)"""
    rows = POLICIES[policy]["rows"]
    built = content_blocks.build(run, clause_doc)
    blocks = built["blocks"]
    over = (content or {}) if rows["text"]["cutter"] == "adaptive" else {}
    out = CUTTERS[rows["text"]["cutter"]](run, tools, blocks, over)  # 정책 판마다 자르기 하나(아래 assert) · adaptive 는 그 안에서 블록 종류별 규칙
    owner = {p["ref"]: b["id"] for b in blocks for p in b["parts"]}
    mark(out["pieces"], owner, blocks, rows)
    mark(out["units"], owner, blocks, rows)
    checks = block_check.check(run, out, tools, rechunk=POLICIES[policy]["rechunk"])  # 단위마다 검사 · adaptive 만 실패 단위 다시 자름(A4)
    mark(out["pieces"], owner, blocks, rows)  # 다시 자른 조각에도 블록 · 종류
    if rows["text"]["cutter"] == "adaptive":
        repeated(out)
    kinds = Counter(b["kind"] for b in blocks)
    told = {"asked": content, "followed": bool(over), "why": None if over or not content else f"{policy} 는 기본값이라 출력을 안 바꿈 — adaptive@v1 에서만 따름"}
    return out | {"blocks": decisions(blocks, out, policy, over),
                  "content": {"policy": policy, "status": POLICIES[policy]["status"], "blocks": dict(kinds), "skipped": len(built["skipped"]),
                              "clause_doc": clause_doc, "rows": {k: rows[k] for k in sorted(kinds)}, "user_content": told if content else None, "checks": checks}}


assert all(len({r["cutter"] for r in p["rows"].values()}) == 1 and set(p["rows"]) == set(content_blocks.KINDS) for p in POLICIES.values())
