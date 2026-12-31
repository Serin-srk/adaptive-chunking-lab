"""적응형 자르기(A3 · 정책 adaptive-v1) — 콘텐츠 블록(content_blocks)마다 종류 · 길이 · 복잡도로 자르기와 크기를 고른다 · plan.md 3-2.

출력은 layered.build 와 같은 모양(units · pieces · 단위 ↔ 조각 번호 · 관계) — 조립(layered.assembler) · 청크 기록 · 검색 · 점검을 그대로 씀.
단위 · 조각마다 고른 크기(unit_size · piece_size)와 규칙(장부 K11 ~ K17 · 후보)을 붙임. 크기 숫자는 가정(A0 진단 방향만 따름 · 검증 전).
- 본문 · 제목 K11: 같은 절 문단을 256까지 담은 단위 · 조각은 문장이 길면(평균 40토큰 이상) 단위 통째, 아니면 Recursive 128
- 조항 K12: 조 하나 = 단위(1024까지 · 넘으면 항 · 호 경계로 512씩 + 조 머리 반복) · 조각은 항 · 호 경계로 256씩 + 조 머리
- 목록 K13: 항목 경계로 256까지 단위 · 조각은 항목 경계로 128 · 바로 앞 같은 절 글이 쌍점으로 끝나면(목록 소개 글) 그 앞 32토큰을 단위 · 조각마다 앞에
- 표 K14: 표 하나(캡션 · 각주 포함) = 단위 · 512 이하면 조각 통째, 넘으면 행 묶음 + 머리 + 캡션 — 행이 짧으면(16토큰 이하) 256 · 길면(64 이상) 1024 · 그 밖 512
  · 묶음이 구역 줄(「Monday to Friday」 한 줄) 아래 중간부터면 그 구역 줄도, 각주가 짧으면 각주도 묶음마다(2026-12-31)
- 그림 K15: 설명 + 캡션 통째(384 넘으면 Recursive 256) · 수식 K16: 앞 문단 + 수식 + 뒤 글 384까지 통째
- 복합 K17: 1024 이하면 단위 하나 · 안의 글은 조항 규칙, 표는 표 규칙, 그림 · 수식은 통째
제목만 있고 바로 표 · 목록 · 조항이 오면 제목 자리를 그 단위 · 첫 조각 앞에 붙임
사용자 지정(정책 파일 content · A5 · 모양은 user_content.py): 종류마다 방식(「text」 = 본문 규칙 K11 · 「fixed@n」 = 블록 자리 안 고정 n 창 — 규칙 이름 「사용자 지정(…)」)
· 크기(unit · piece — 종류 규칙은 그대로, 크기만 바꾸고 그 크기의 Recursive 도구를 씀). 정하지 않은 종류는 위 기본값 · 기본 도구 그대로(출력 같음)
"""

import layered
import mixed
import structured
import user_content
from user_content import sized, splitter
from chunk_pieces import Tools, joined, mean_sentence, pack, spans_of, split_long, unit  # noqa: F401 — 바탕 도구(나눈 파일 · chunk_rules.pack 로도 부름)

TEXT_UNIT, LONG_SENTENCE, SMALL = 256, 40, 128
CLAUSE_UNIT, CLAUSE_PART, CLAUSE_PIECE = 1024, 512, 256
LIST_UNIT, LIST_PIECE = 256, 128
TABLE_WHOLE, SHORT_ROW, LONG_ROW = 512, 16, 64
REPEAT = 4  # shortcut: 묶음마다 되풀이하는 구역 줄 · 각주는 저마다 묶음 크기의 1/4 까지(가정 · 안 잼) — 긴 각주가 필요한 표가 나오면 재서 정함
FIGURE_PIECE = FORMULA_UNIT = 384
TEXTISH = {"text", "heading"}
USER = "사용자 지정"


def text_units(src: str, blocks: list[dict], t: Tools, key: str = "text") -> list[dict]:
    """K11 — 같은 절 문단 · 제목을 256까지(structured 문장 담기 그대로) · 조각 크기는 문장 길이로(사용자가 piece 를 정했으면 그 크기)
    key = 크기를 읽을 종류(사용자 지정 「text」 로 다른 종류를 자를 때 그 종류의 크기)"""
    sec = blocks[0]["section"]
    size, usplit = sized(t, key, "unit", TEXT_UNIT, t.split256)
    chosen = (t.size.get(key) or {}).get("piece")
    pieces = [sp for b in blocks for p in b["parts"] if p["at"]
              for sp in structured.text_pieces(src, {"label": p["label"], "s": p["at"][0], "e": p["at"][1]}, t.count, usplit, t.cut, size)]
    out = []
    for spans in structured.pack(src, pieces, t.count, size):
        whole = structured.make(src, spans, "text", sec)
        long = chosen is None and mean_sentence(src, spans, t) >= LONG_SENTENCE
        piece, psplit = (size, None) if long else sized(t, key, "piece", SMALL, t.split128)
        ps = [whole] if long or t.count(whole["text"]) <= piece else layered.piece_parts(src, whole | {"rows": [whole]}, t.count, psplit, piece)
        out.append(unit(whole, ps, "text", size, piece, "K11"))
    return out


def head_of(src: str, spans, t: Tools) -> tuple[int, int]:
    a, b = spans[0]
    return a, a + t.cut(src[a:b], structured.HEAD)


def clause_units(src: str, b: dict, t: Tools, head: tuple[int, int] | None = None) -> list[dict]:
    """K12 — 조 하나 = 단위(1024까지) · 넘으면 항 경계 512씩 · 조각은 항 경계 256씩 · 둘째부터 조 머리(복합 안 글 묶음은 받은 조 머리)"""
    spans, sec = spans_of(b), b["section"]
    head = head or head_of(src, spans, t)
    size = sized(t, "clause", "unit", CLAUSE_UNIT)[0]
    part, gsplit = (CLAUSE_PART, t.split256) if size == CLAUSE_UNIT else (max(128, size // 2), splitter(max(128, size // 2)))  # 넘으면 단위 반씩
    piece, psplit = sized(t, "clause", "piece", CLAUSE_PIECE, t.split256)
    groups = [spans] if t.count(joined(src, spans)) <= size else pack(src, spans, part, gsplit, t, head)
    out = []
    for i, g in enumerate(groups):
        body = g[1:] if i and g[0] == head else g  # 둘째 묶음부터 붙인 머리만 뺌(짧은 조 머리 「제1조(목적)」 는 머리 == 줄 전체 · R1 실측)
        packs = pack(src, body, piece, psplit, t, head, 0 if i else 1)  # 둘째 단위부터는 첫 조각에도 조 머리
        carry = head in [sp for p in packs for sp in p] and not any(a <= head[0] < b for a, b in g)  # 복합 안 표 뒤 글 묶음: 조각에 반복한 조 머리가 묶음 밖 — 단위도 담음(조각 refs ⊆ 단위 refs)
        ps = [structured.make(src, p, "text", sec) for p in packs]
        out.append(unit(structured.make(src, [head] * carry + g, "text", sec), ps, "text", size, piece, "K12"))
    return out


def list_units(src: str, b: dict, t: Tools) -> list[dict]:
    """K13 — 항목 경계로 256까지 단위 · 조각은 128 · 목록 머리(b 의 lead — 바로 앞 같은 절 글이 쌍점으로 끝날 때 그 앞 32토큰)를 단위 · 조각마다 앞에(plan.md 3-2)"""
    sec, (size, usplit), (piece, psplit) = b["section"], sized(t, "list", "unit", LIST_UNIT, t.split128), sized(t, "list", "piece", LIST_PIECE, t.split128)
    head = b.get("lead")
    return [unit(structured.make(src, [head] * bool(head) + g, "text", sec), [structured.make(src, p, "text", sec) for p in pack(src, g, piece, psplit, t, head, 0)],
                 "text", size, piece, "K13") for g in pack(src, spans_of(b), size, usplit, t)]


def table_size(src: str, s: int, e: int, t: Tools) -> int:
    rows = [ln for ln in src[s:e].splitlines() if ln.strip().startswith("|")]
    per = t.count(src[s:e]) / max(1, len(rows))
    return 256 if per <= SHORT_ROW else 1024 if per >= LONG_ROW else TABLE_WHOLE


def section_row(line: str) -> bool:
    """구역 줄 — 한 줄이 통째로 아래 행들의 제목(병합 칸은 같은 글이 칸마다 되풀이 · 아니면 첫 칸만 참)"""
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    full = [c for c in cells if c]
    return line.strip().startswith("|") and len(cells) >= 3 and len(set(full)) == 1 and (len(full) > 1 or bool(cells[0])) and any(ch.isalnum() for ch in full[0])


def table_rows(src: str, s: int, e: int, count, size: int, extra: int = 0) -> list[dict]:
    """표 하나 → 행 묶음(mixed.table_parts 와 같되 머리 = 표 앞 줄(「(단위: 천명)」 · 표 이름) + 첫 「|」 줄 + 구분 줄)
    mixed.table_parts 는 첫 두 줄을 머리로 반복해 앞 줄이 있는 표에서 진짜 머리 행을 잃음(R3b · A4 검사가 찾음) — 두 층(layered-v1)은 그대로 둠
    묶음이 구역 줄 아래 중간부터면 그 구역 줄을 머리 뒤에 · extra = 부르는 쪽이 묶음마다 덧붙일 토큰
    shortcut: 가장 가까운 구역 줄 하나만 — 두 겹 구역(큰 구역 > 작은 구역) 표에서 큰 구역이 필요해지면 겹으로"""
    lines = mixed.line_spans(src, s, e)
    first = next((i for i, (a, b) in enumerate(lines) if src[a:b].strip().startswith("|")), None)
    if first is None or count(src[s:e]) <= size or len(lines) - first <= 3:
        return mixed.table_parts(src, s, e, count, size)
    cut = first + 1 + (first + 1 < len(lines) and set(src[slice(*lines[first + 1])].strip()) <= set("|:- "))
    head, body = (lines[0][0], lines[cut - 1][1]), lines[cut:]
    lines_of = lambda spans: "\n".join(src[a:b] for a, b in spans)  # noqa: E731
    groups, cur, tops, above = [], [], [head], None  # tops = 이 묶음 앞에 되풀이할 줄 · above = 지금 구역 줄
    for row in body:
        starts = section_row(src[slice(*row)])
        if cur and count(lines_of(tops + cur + [row])) + extra > size:
            groups.append((tops, cur))
            cur, tops = [], [head] + ([above] if above and not starts else [])
        cur.append(row)
        if starts:  # 너무 긴 구역 줄이면 앞 구역 줄도 버림 — 틀린 제목을 붙이느니 안 붙임
            above = row if count(src[slice(*row)]) <= size // REPEAT else None
    groups.append((tops, cur))
    return [{"text": lines_of(tops + g), "at": None, "spans": tops + [(g[0][0], g[-1][1])], "kind": "table"} for tops, g in groups]


def table_spans(src: str, s: int, e: int, notes: list, size: int, t: Tools) -> list[list[tuple[int, int]]]:
    """행 묶음마다 자리 — 짧은 각주(notes)는 묶음마다, 길면 마지막 묶음에만"""
    n = t.count(joined(src, notes)) if notes else 0
    short = n <= size // REPEAT
    rows = table_rows(src, s, e, t.count, size, n if short else 0)
    return [[tuple(x) for x in r["spans"]] + (notes if short or i == len(rows) - 1 else []) for i, r in enumerate(rows)]


def table_units(src: str, b: dict, t: Tools) -> list[dict]:
    """K14 — 표 하나(캡션 · 각주) = 단위 · 512 이하면 통째, 넘으면 행 길이로 고른 크기의 행 묶음 + 머리 + 구역 줄 + 캡션(각주는 짧으면 묶음마다 · 길면 마지막 묶음)"""
    sec, by = b["section"], {k: [tuple(p["at"]) for p in b["parts"] if p["at"] and p["label"] in labels]
                             for k, labels in (("cap", {"caption"}), ("tab", mixed.TABLES), ("note", {"footnote"}))}
    if not by["tab"]:
        return text_units(src, [b], t)
    s, e = by["tab"][0]
    inside = {c for c in by["cap"] if src[s:e].startswith(src[c[0]:c[1]])}  # Docling 표 글은 캡션을 첫 줄에 이미 담음 — 캡션 요소를 또 붙이면 두 번(2026-12-10)
    size = (t.size.get("table") or {}).get("piece") or (TABLE_WHOLE if t.count(src[s:e]) <= TABLE_WHOLE else table_size(src, s, e, t))  # 사용자 크기면 그 행 묶음
    ps = [structured.make(src, [c for c in by["cap"] if c not in inside] + sp, "table", sec) for sp in table_spans(src, s, e, by["note"], size, t)]
    return [unit(structured.make(src, [sp for sp in spans_of(b) if sp not in inside], "table", sec), ps, "table", None, size, "K14")]


def figure_units(src: str, b: dict, t: Tools) -> list[dict]:
    """K15 — 설명 + 캡션 통째 · 384 넘으면 Recursive 256"""
    whole, (size, split) = structured.make(src, spans_of(b), "text", b["section"]), sized(t, "figure", "piece", FIGURE_PIECE, t.split256)
    ps = [whole] if t.count(whole["text"]) <= size else [structured.make(src, [sp], "text", b["section"]) for sp in split_long(src, whole["spans"], 0, split, t)]
    return [unit(whole, ps, "text", size, size, "K15")]


def mixed_units(src: str, b: dict, t: Tools) -> list[dict]:
    """K17 — 조항 안 표 · 그림 · 수식: 글 묶음은 조항 규칙 · 표는 표 규칙 · 그림 · 수식은 통째 / 1024 이하면 단위 하나로 합침"""
    segs, cur = [], []
    for p in b["parts"]:
        if p["label"] in mixed.TABLES | {"picture", "chart", "formula"}:
            segs += ([cur] if cur else []) + [[p]]
            cur = []
        elif p["at"]:
            cur.append(p)
    segs += [cur] if cur else []
    rule, head = {"table": table_units, "picture": figure_units, "chart": figure_units, "formula": figure_units}, head_of(src, spans_of(b), t)
    out = [u for seg in segs if spans_of({"parts": seg})
           for u in (rule[seg[0]["label"]](src, b | {"parts": seg}, t) if seg[0]["label"] in rule else clause_units(src, b | {"parts": seg}, t, head))]
    size = sized(t, "mixed", "unit", CLAUSE_UNIT)[0]
    if t.count(joined(src, spans_of(b))) > size:
        return [u | {"rule": "K17"} for u in out]
    return [unit(structured.make(src, spans_of(b), "text", b["section"]), [p for u in out for p in u["pieces"]], "text", size, sized(t, "clause", "piece", CLAUSE_PIECE)[0], "K17")]


def formula_unit(src: str, blocks: list[dict], i: int, prev: dict | None, t: Tools) -> tuple[dict, int, bool]:
    """K16 — [앞 문단] + 수식 + 같은 절 뒤 글 · 목록을 384까지 · (단위, 다음 블록 번호, 앞 문단을 썼나)"""
    f, spans, size = blocks[i], spans_of(blocks[i]), sized(t, "formula", "unit", FORMULA_UNIT)[0]
    used = bool(prev) and t.count(joined(src, spans_of(prev) + spans)) <= size
    spans = (spans_of(prev) if used else []) + spans
    j = i + 1
    while j < len(blocks) and blocks[j]["section"] == f["section"] and blocks[j]["kind"] in ("text", "list") \
            and t.count(joined(src, spans + spans_of(blocks[j]))) <= size:
        spans += spans_of(blocks[j])
        j += 1
    whole = structured.make(src, spans, "formula", f["section"])
    return unit(whole, [whole], "formula", size, size, "K16"), j, used


def windows(src: str, spans, t, n: int = 256) -> list[list[tuple[int, int]]]:
    """고정 n 토큰 창 — 자리 안에서만(블록 Fallback F3 = 256 · 사용자 지정 fixed@n)"""
    runs = []
    for a, b in layered.merged(spans):  # 사이가 빈칸뿐인 자리는 이어 붙임 — 제목 · 표 사이 빈 줄로 2토큰 창이 생기지 않게
        if runs and not src[runs[-1][1]:a].strip():
            runs[-1] = (runs[-1][0], b)
        else:
            runs.append((a, b))
    out = []
    for a, b in runs:
        while a < b and src[a:b].strip():
            e = a + max(1, t.cut(src[a:b], n))
            out.append([(a, e)])
            a = e
    return out


def user_units(src: str, b: dict, t: Tools, how: str) -> list[dict]:
    """정책 파일 content 로 사용자가 고른 방식 — text = 본문 규칙(K11 · 이 종류의 사용자 크기) · fixed@n = 블록 통째 단위 + 고정 n 창"""
    if how == "text":
        return [u | {"rule": f"{USER}(text)"} for u in text_units(src, [b], t, b["kind"])]
    n, whole = int(how.split("@")[1]), structured.make(src, spans_of(b), "text", b["section"])
    return [unit(whole, [structured.make(src, w, "text", b["section"]) for w in windows(src, spans_of(b), t, n)], "text", None, n, f"{USER}({how})")]


RULES = {"clause": clause_units, "list": list_units, "table": table_units, "figure": figure_units, "mixed": mixed_units}


def with_lead(src: str, u: dict, lead: list) -> dict:
    """앞 제목 자리를 단위 · 첫 조각 앞에"""
    if not lead:
        return u
    first = u["pieces"][0]
    return u | {"part": structured.make(src, lead + u["part"]["spans"], u["part"]["kind"], u["part"]["sec"]),
                "pieces": [structured.make(src, lead + first["spans"], first["kind"], first["sec"])] + u["pieces"][1:]}


def list_lead(src: str, b: dict, buf: list[dict], t: Tools) -> dict:
    """목록 바로 앞 글이 「…:」로 끝나면 그 소개 글을 목록 단위 앞에(lead) — buf 는 같은 절(절이 바뀌면 비움)"""
    last = spans_of(buf[-1])[-1:] if b["kind"] == "list" and buf and buf[-1]["kind"] == "text" else []
    if last and src[slice(*last[0])].rstrip().endswith((":", "：")):  # 목록을 소개하는 글만 — 슬라이드 제목까지 붙이면 경쟁 조각이 늘어남(R2D2)
        return b | {"lead": head_of(src, last, t)}
    return b


def plan_units(src: str, blocks: list[dict], t: Tools) -> list[dict]:
    """블록 순서대로 단위 — 같은 절 글 · 제목은 모아 담고, 그 밖 종류는 규칙대로.
    제목만 모였으면(「1. 총칙」 바로 뒤 「1.1 목적」처럼 절이 바뀌어도) 다음 단위 · 첫 조각 앞에 붙임 — 제목만 든 조각을 안 만듦 · 문서 끝에 남으면 제목 단위"""
    out, buf, lead, i = [], [], [], 0

    def emit(new: list[dict]) -> None:
        nonlocal lead
        if new:
            out.extend([with_lead(src, new[0], [sp for h in lead for sp in spans_of(h)])] + new[1:])
            lead = []

    def flush() -> None:
        nonlocal buf
        if buf and all(h["kind"] == "heading" for h in buf) and t.count(joined(src, [sp for h in buf for sp in spans_of(h)])) <= 2 * structured.HEAD:
            lead.extend(buf)  # 짧은 제목만 — 본문이 제목으로 읽힌 긴 「제목」을 붙이면 조각이 커짐(R10 3,474토큰)
        elif buf:
            emit(text_units(src, buf, t))
        buf = []
    while i < len(blocks):
        b = blocks[i]
        if buf and buf[-1]["section"] != b["section"]:
            flush()
        how = (t.size.get(b["kind"]) or {}).get("method")  # 사용자 지정 방식(정책 파일 content)이 정책 규칙보다 먼저
        if b["kind"] in TEXTISH and not how:
            buf.append(b)
            i += 1
            continue
        if b["kind"] == "formula" and not how:
            prev = buf.pop() if buf and buf[-1]["kind"] == "text" else None
            new, i, used = formula_unit(src, blocks, i, prev, t)
            buf += [prev] if prev and not used else []
            flush()
            emit([new])
            continue
        b = list_lead(src, b, buf, t)
        flush()
        emit(user_units(src, b, t, how) if how else RULES[b["kind"]](src, b, t))
        i += 1
    flush()
    return out + (text_units(src, lead, t) if lead else [])


def build(run: dict, tools, blocks: list[dict], over: dict | None = None) -> dict:
    """{units, pieces} — layered.build 와 같은 모양 + 단위 · 조각마다 unit_size · piece_size · rule · over = 종류별 사용자 지정(정책 파일 content)"""
    (count, split256, cut), split128 = tools
    src, t = run["source_text"], Tools(count, split128, split256, cut, user_content.normalize(over))
    units = plan_units(src, blocks, t)
    urec = mixed.records([u["part"] for u in units], run["elements"], count)
    pieces, owner = [], []
    for ui, (u, rec) in enumerate(zip(units, urec)):
        rec |= {"section": u["part"]["sec"], "kind": u["kind"], "pieces": [], "unit_size": u["unit_size"], "piece_size": u["piece_size"], "rule": u["rule"]}
        for p in u["pieces"]:
            rec["pieces"].append(len(owner))
            pieces.append(p)
            owner.append(ui)
    prec = mixed.records(pieces, run["elements"], count)
    for pc, ui in zip(prec, owner):
        pc |= {"unit": ui, "section": urec[ui]["section"]} | {k: urec[ui][k] for k in ("unit_size", "piece_size", "rule")}
    layered.link(urec, {e["ref"]: e["label"] for e in run["elements"]})
    return {"units": urec, "pieces": prec}
