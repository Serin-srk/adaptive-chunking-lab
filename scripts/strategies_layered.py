"""두 층 모드(`layered@128`) — 파이프라인에서 고를 수 있는 독립 방식(내부 기록 · 설계 structure-chunking/design.md).

자르는 코드는 실험 그대로(`layered.build` · 크기 · 규칙 plan3): 구조 층 = 단위(절 안 글 ≤256 · 표 하나 · 수식 + 설명 ≤384),
검색 층 = 단위 안 조각(글 128 · 표 행 묶음 ≤512 + 머리 · 수식 통째). 벡터는 검색 조각만, 단위는 넘길 글을 조립할 때(`layered.assembler`).
입력은 DoclingDocument 본문 글(source_map) · 요소 자리뿐 — 형식 · 언어 무관. strategies.py 의 one_strategy 가 늦게 불러 씀.
실패(예외 · 본문 없음 · 덮는 몫 < COVER_MIN)는 파이프라인이 기본값으로 바꿈.
"""
import functools

import chunk_rules
import content_policy
import figures
import layout_class
import layered
import mixed
import structured
from source_map import elements as doc_elements
from source_map import heading_before, source_text
from strategies import INPUT, entry

KEY = f"layered@{layered.PIECE}"
POLICY = "layered-v1"  # 블록 정책 판(content_policy.POLICIES) — 두 층(2026-12-02 부터 1차 Fallback)
ADAPTIVE = "adaptive@v1"  # 기본(정책 adaptive-v1 · K18 검증 완료 · 2026-12-02)
POLICY_OF = {KEY: POLICY, ADAPTIVE: "adaptive-v1"}
COVER_MIN = 0.99  # 별도 검증 묶음의 두 층은 99.80%(빠진 것은 낱말 끝 빈칸) — 이보다 낮으면 글이 빠진 것으로 보고 기본값으로


def has_body(doc):
    return None if source_text(doc)[0].strip() else "본문 글 없음"


@functools.cache
def tools():
    """((count, split256, cut), split128) — 실험과 같은 BGE-M3 토크나이저 도구"""
    count, split256, cut = structured.tools()
    return (count, split256, cut), mixed.tools()[0]


def piece_at(text: str, p: dict) -> tuple[int, int] | None:
    """조각 자리 — 조각이 준 자리, 없으면 자기 요소 자리(spans)의 처음~끝이 이음 공백만 다른 한 덩어리일 때 그 자리.
    찾지 않음(조각 K — 반복 글에서 다른 자리를 고르지 않게) · 머리 반복 표 조각처럼 한 덩어리가 아니면 None"""
    if p.get("at"):
        return tuple(p["at"])
    if not p.get("spans"):
        return None
    lo, hi = min(s for _, s, _ in p["spans"]), max(e for _, _, e in p["spans"])
    return (lo, hi) if "".join(text[lo:hi].split()) == "".join(p["text"].split()) else None


def clause_doc(doc) -> bool:
    """조항식 문서인가(규칙 · 무료 · 확실할 때만) — 블록 분석의 번호 조항 판단용 · 파이프라인은 생김새 판정(투표)을 clause 로 넘김(A5)"""
    kind, sure = layout_class.classify(layout_class.features(doc))
    return kind == "clause" and sure


def run(doc, policy: str = POLICY, clause: bool | None = None, content: dict | None = None) -> dict:
    """{rows(검색 조각 · unit · section · kind), units(구조 단위 · 조각 번호 · 관계), coverage, content, blocks(블록 결정 기록)}
    clause = 조항식 문서인가(파이프라인 생김새 판정 · None 이면 여기서 규칙으로) · content = 정책 파일의 종류별 사용자 지정"""
    text, spans = source_text(doc)
    shaped = {"meta": {}, "source_text": text, "elements": doc_elements(doc)}  # run.json 과 같은 모양(실험 입력 그대로)
    built = content_policy.cut(shaped, policy, tools(), clause_doc(doc) if clause is None else clause, content)  # layered-v1 = layered.build 그대로 · adaptive-v1 = 블록 종류별 규칙 + 조각마다 블록 · 종류 · 크기 · 규칙
    cover = {k: round(layered.coverage(text, shaped["elements"], built[k]), 4) for k in ("pieces", "units")}
    if cover["pieces"] < COVER_MIN:
        raise ValueError(f"검색 조각이 본문 글의 {cover['pieces']:.2%} 만 덮음(기준 {COVER_MIN:.0%})")
    items = {it.self_ref: it for _, _, it in spans}
    rows = [{"text": p["text"], "context": p["context"], "items": [items[r] for r in p["refs"] if r in items],
             "headings": heading_before(spans, p["spans"][0][1]) if p["spans"] else [],
             "kind": p["kind"], "unit": p["unit"], "section": p["section"], "at": piece_at(text, p),
             "cuts": [(a, b) for _, a, b in p.get("spans") or []]} | {k: p[k] for k in content_policy.MARKS}
            for p in built["pieces"]]
    pics = {pic.self_ref: k[0] for pic in doc.pictures if (k := figures.kind_of(pic))}  # 그림 종류(R4 · 있으면)
    units = [{"id": i, "kind": u["kind"], "section": u["section"], "tokens": u["tokens"], "text": u["text"], "at": u["at"], "figures": [pics[r] for r in u["refs"] if r in pics],
              "refs": u["refs"], "pieces": u["pieces"], "links": u["links"]} | {k: u[k] for k in content_policy.MARKS} for i, u in enumerate(built["units"])]
    return {"rows": rows, "units": units, "coverage": cover, "content": built["content"], "blocks": built["blocks"]}


def layered_entry(key: str) -> dict:
    if key not in POLICY_OF:
        raise KeyError(f"모르는 청킹 방식: {key} (두 층은 {KEY} · 적응형은 {ADAPTIVE} — 크기는 검증한 값만)")
    if key == ADAPTIVE:
        return adaptive_entry()
    return entry("두 층 · 구조 단위 + 검색 조각 128", "자체+LangChain", "구조 가변 단위 + 단위 안 Recursive 128",
                 "구조 층(절 안 글 256 · 표 하나 · 수식 + 설명 384)을 지키고, 그 안을 작게(글 128 · 표 행 묶음 512) 잘라 찾은 뒤 "
                 "넘길 때 단위 통째 + 같은 절 앞뒤로 384까지 붙임",
                 {"검색 조각(토큰)": layered.PIECE, "채우기(토큰)": layered.FILL, "글 단위(토큰)": structured.TEXT,
                  "표 행 묶음(토큰)": mixed.TABLE_SIZE, "수식 묶음(토큰)": structured.FORMULA, "입력": INPUT}, run, has_body)


def adaptive_entry() -> dict:
    return entry("적응형 · 콘텐츠 블록별 방식 · 크기", "자체+LangChain", "블록 종류 · 길이 · 복잡도로 자르기와 크기 고르기",
                 "본문 256/128(긴 문장 256) · 조 하나 1024 + 항 256 · 목록 256/128 · 표 하나 + 행 묶음 256/512/1024 · 그림 384 · 수식 384 · 복합 — "
                 "넘길 때는 두 층과 같은 조립(단위 핵심 + 같은 절 384)",
                 {"본문 단위(토큰)": chunk_rules.TEXT_UNIT, "조항 단위(토큰)": chunk_rules.CLAUSE_UNIT, "조항 조각(토큰)": chunk_rules.CLAUSE_PIECE,
                  "목록 단위 · 조각(토큰)": f"{chunk_rules.LIST_UNIT} · {chunk_rules.LIST_PIECE}", "표 통째(토큰)": chunk_rules.TABLE_WHOLE,
                  "그림 · 수식(토큰)": chunk_rules.FIGURE_PIECE, "입력": INPUT}, functools.partial(run, policy="adaptive-v1"), has_body)
