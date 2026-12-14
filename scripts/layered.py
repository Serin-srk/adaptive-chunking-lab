"""두 층 청킹(설계 design.md · 최소 검증 plan3.md) — 구조 층(단위) + 검색 층(단위 안 작은 조각) + 종류별 조립.

- 단위 = 구조 가변(structured.build_parts) 조각 · 한 표의 행 묶음들은 한 단위 · 단위끼리 관계(같은 절 앞뒤 · 수식 → 정의 표 · 목록)
- 검색 조각 = 단위 안에서만: 글 128(Recursive 128/16) · 표 행 묶음 512(머리 · 캡션) · 수식 묶음 통째
- 조립 = 찾은 조각 → 핵심(글: 단위 통째 · 표: 그 행 묶음 · 수식: 단위 + 정의 단위 첫 조각) + 같은 절 앞뒤 조각으로 FILL 까지 · 중복은 neighbors.passed 가 뺌
모두 원본 자리(spans) · 요소 번호(refs) · 종류 · 절 · 단위 번호를 기록(mixed.records 재사용)
"""
import mixed
import structured

PIECE, FILL, MIN_TOKENS = 128, 384, 10


def table_ref(elements: list[dict], part: dict) -> str | None:
    """표 조각이 속한 표 요소 번호(마지막 자리 = 표 행)"""
    s = part["spans"][-1][0]
    return next((e["ref"] for e in elements if e["label"] in mixed.TABLES and e.get("at") and e["at"][0] <= s < e["at"][1]), None)


def merged(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = []
    for s, e in sorted(set(map(tuple, spans))):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def unit_parts(run: dict, count, split256, cut) -> list[dict]:
    """구조 층: C4 조각을 단위로 · 같은 표의 행 묶음은 한 단위(rows 에 행 묶음들)"""
    src, out = run["source_text"], []
    for p in structured.build_parts(run, count, split256, cut):
        ref = table_ref(run["elements"], p) if p["kind"] == "table" else None
        if ref and out and out[-1]["table"] == ref:
            out[-1]["rows"].append(p)
        else:
            out.append({"kind": p["kind"], "sec": p["sec"], "table": ref, "rows": [p]})
    for u in out:
        u |= structured.make(src, merged([sp for r in u["rows"] for sp in r["spans"]]), u["kind"], u["sec"])
    return out


def piece_parts(src: str, u: dict, count, split128, limit: int = PIECE) -> list[dict]:
    """검색 층: 단위 하나 → 조각들(단위 밖으로 안 나감) · limit · split128 은 적응형의 사용자 크기만 바꿈"""
    if u["kind"] == "table":
        return list(u["rows"])
    if u["kind"] == "formula" or count(u["text"]) <= limit:
        return [structured.make(src, u["spans"], u["kind"], u["sec"])]
    out, head, spans = [], [], u["rows"][0]["spans"]
    for i, (s, e) in enumerate(spans):
        nxt = spans[i + 1][0] if i + 1 < len(spans) else None
        if nxt is not None and nxt > e + 2 and "\n\n" not in src[e:nxt]:  # 같은 요소 안에서 건너뛴 자리 = 긴 목록 항목의 다시 붙인 머리(structured.text_pieces) — 혼자 두면 단위마다 같은 조각(2026-12-10)
            head.append((s, e))
            continue
        for p in mixed.text_parts(src, s, e, split128):
            if not p["text"].strip() or not p["spans"]:
                continue
            q = structured.make(src, head + p["spans"], "text", u["sec"])
            head = []
            if out and (count(q["text"]) < MIN_TOKENS or count(out[-1]["text"]) < MIN_TOKENS):
                out[-1] = structured.make(src, out[-1]["spans"] + q["spans"], "text", u["sec"])
            else:
                out.append(q)
    return out


def link(units: list[dict], labels: dict[str, str]) -> None:
    """관계: 같은 절 앞 · 뒤 단위 · 수식 → 바로 다음 같은 절 단위가 표 · 목록이면 「정의」"""
    for i, u in enumerate(units):
        same = lambda j: 0 <= j < len(units) and units[j]["section"] == u["section"]
        u["links"] = {"prev": i - 1 if same(i - 1) else None, "next": i + 1 if same(i + 1) else None, "defines": None}
        nxt = units[i + 1] if same(i + 1) else None
        if u["kind"] == "formula" and nxt and (nxt["kind"] == "table" or labels.get((nxt["refs"] or [""])[0]) == "list_item"):
            u["links"]["defines"] = i + 1


def build(run: dict, tools256, split128) -> dict:
    """{units, pieces} — 둘 다 chunk 기록 모양(text · context · tokens · at · spans · refs · kind) + section · 단위 ↔ 조각 번호"""
    count, split256, cut = tools256
    src, parts = run["source_text"], unit_parts(run, count, split256, cut)
    units = mixed.records(parts, run["elements"], count)
    pieces, owner = [], []
    for ui, (u, p) in enumerate(zip(units, parts)):
        u |= {"section": p["sec"], "kind": p["kind"], "pieces": []}
        for q in piece_parts(src, p, count, split128):
            u["pieces"].append(len(owner))
            pieces.append(q)
            owner.append(ui)
    pieces = mixed.records(pieces, run["elements"], count)
    for pc, ui in zip(pieces, owner):
        pc |= {"unit": ui, "section": units[ui]["section"], "kind": units[ui]["kind"]}
    link(units, {e["ref"]: e["label"] for e in run["elements"]})
    return {"units": units, "pieces": pieces}


def assembler(units: list[dict], pieces: list[dict]):
    """around(i) — 찾은 조각 i 로 넘길 조각 번호들: 핵심(자르지 않음) + 같은 절 앞뒤로 FILL 까지"""
    by_sec: dict[int, list[int]] = {}
    for j, p in enumerate(pieces):
        by_sec.setdefault(p["section"], []).append(j)

    def around(i: int) -> list[int]:
        u = units[pieces[i]["unit"]]
        if u.get("repeat"):  # 적응형이 붙인 반복 글(쪽 머리 · 로고) — 이웃으로 넓히지 않음 · 두 층 단위엔 이 칸이 없음
            return [i]
        core = [i] if u["kind"] == "table" else list(u["pieces"])
        if u["kind"] == "formula" and u["links"]["defines"] is not None:
            core += units[u["links"]["defines"]]["pieces"][:1]
        size, row = sum(pieces[j]["tokens"] for j in core), by_sec[pieces[i]["section"]]
        lo, hi, grew = min(row.index(j) for j in core if j in row), max(row.index(j) for j in core if j in row), True
        while grew:
            grew = False
            for k in (hi + 1, lo - 1):
                if 0 <= k < len(row) and row[k] not in core and size + pieces[row[k]]["tokens"] <= FILL:
                    core.append(row[k])
                    size += pieces[row[k]]["tokens"]
                    lo, hi, grew = min(lo, k), max(hi, k), True
        return sorted(set(core))
    return around


def coverage(src: str, elements: list[dict], chunks: list[dict]) -> float:
    """정보 누락 검사 — 본문 요소 글자(쪽 머리 · 꼬리 · 빈 요소 빼고) 중 조각 자리(spans)가 덮는 몫(1.0 = 빠진 글 없음).
    빈칸은 세지 않음 — Recursive 가 조각 끝 공백을 떼어 「빠진 글」로 잡히던 것(2026-11-28 회귀 시험 · wiki_duck 98.54%)"""
    marks = [0]
    for ch in src:  # marks[i] = src[:i] 의 빈칸 아닌 글자 수
        marks.append(marks[-1] + (not ch.isspace()))
    size = lambda s, e: marks[e] - marks[s]
    tables = [src[e["at"][0]:e["at"][1]] for e in elements if e.get("at") and e["label"] in mixed.TABLES]
    inside = lambda e: e["label"] == "caption" and any(t.startswith(src[e["at"][0]:e["at"][1]]) for t in tables)  # 표 글 첫 줄에 이미 있는 캡션(Docling) — 같은 글이라 빠진 글 아님(2026-12-10)
    content = merged([tuple(e["at"]) for e in elements if e.get("at") and e["label"] not in structured.FURNITURE
                      and src[e["at"][0]:e["at"][1]].strip() and not inside(e)])
    have, hit, j = merged([(s, e) for c in chunks for _, s, e in c.get("spans") or []]), 0, 0
    for s, e in content:  # 둘 다 정렬 · 겹침 없음 — 한 번 훑기
        while j < len(have) and have[j][1] <= s:
            j += 1
        k = j
        while k < len(have) and have[k][0] < e:
            hit += size(max(s, have[k][0]), min(e, have[k][1]))
            k += 1
    total = sum(size(s, e) for s, e in content)
    return hit / total if total else 1.0
