"""블록 품질 검사 · 부분 재청킹(A4) — 자른 직후 단위(블록에서 나온 구조 단위)마다 검사하고, 실패한 단위만 다시 자르고 다시 검사한다 · plan.md 3-3.

검사(단위의 조각들):
- 누락: 단위 글(빈칸 빼고) 중 조각이 덮는 몫 < 0.99
- 크기: 조각 토큰 > 고른 조각 크기 + 64(조 머리 · 앞 제목 몫) · 임베딩 입력 > 8,192
- 위치: 조각 글 ≠ 원본 자리 글(빈칸 차이 빼고) · 자리 없는 조각
- 표 머리 · 행 · 열: 표 조각에 그 표 첫 줄(머리)이 없음 · 행 중간에서 끊김 · 줄마다 칸 수가 머리와 다름
- 경계: 조항 · 목록 · 복합 단위에서 조각 한도 안인 요소(항 · 항목)가 두 조각에 걸쳐 갈림 · 수식 요소가 갈림
재청킹(정책 adaptive-v1 만 — layered-v1 은 기본값이라 검사 · 기록만, 출력 그대로):
  1번째 「한 단계 작게」(K19 · 후보): 글 = 조각 크기 반(128 아래로 안 감) Recursive · 표 = 행 묶음 반(256 아래로 안 감) + 머리 → 모든 검사 통과해야
  2번째 「블록 Fallback」(F3 · 후보): 그 단위만 고정 256 토큰 창 → 누락 · 크기 · 위치만 통과하면 받아들임(구조 검사는 경고로 남김)
  그래도 누락 · 크기 · 위치가 실패면 예외 → 파이프라인이 문서 통째 Fallback(F2)
파싱 문제(원본 → Docling 에서 빠진 글 · 글 없는 그림)는 여기서 다루지 않음 — 조각이 덮을 글 자체가 없으므로 재청킹으로 못 고침 · 품질 점검표(quality.json)의 「파싱 누락」 · 복구(--repair)로
"""
import re
from collections import Counter

import chunk_rules
import layered
import mixed
import structured

HARD = ("누락", "크기", "위치")          # 블록 Fallback 뒤에도 남으면 문서 Fallback
SOFT = ("표 머리 · 행 · 열", "경계")    # 고정 256 창이 지키지 못하는 구조 — Fallback 뒤엔 경고로 받아들임
SLACK, MAX_INPUT, COVER = 2 * structured.HEAD, 8192, 0.99
BOUNDED = {"clause", "list", "mixed", "formula"}
_PIPE = re.compile(r"(?<!\\)\|")


def nonspace_prefix(src: str) -> list[int]:
    out = [0]
    for ch in src:
        out.append(out[-1] + (not ch.isspace()))
    return out


def spans(rec: dict) -> list[tuple[int, int]]:
    return [(s, e) for _, s, e in rec.get("spans") or [] if s is not None and e is not None]


def missing(unit: dict, pieces: list[dict], pre: list[int]) -> bool:
    need, have = layered.merged(spans(unit)), layered.merged([sp for p in pieces for sp in spans(p)])
    size = lambda a, b: pre[b] - pre[a]  # noqa: E731
    total = sum(size(a, b) for a, b in need)
    hit = sum(size(max(a, c), min(b, d)) for a, b in need for c, d in have if c < b and a < d)
    return bool(total) and hit / total < COVER


def placed(src: str, p: dict) -> bool:
    got = spans(p)
    return bool(got) and "".join(p["text"].split()) == "".join("".join(src[a:b] for a, b in got).split())


def table_bad(src: str, p: dict, el: dict) -> bool:
    """머리 없음 · 행 중간 끊김 · 칸 수 다름 — el 은 이 조각이 든 표 요소(자리 · 머리)"""
    s, e = el["at"]
    head = next((ln.strip() for ln in src[s:e].splitlines() if ln.strip().startswith("|")), "")  # 표 글 앞 「< 고용률 추이 >」 같은 줄은 머리 아님(R3b)
    rows = [ln.strip() for ln in p["text"].splitlines() if ln.strip().startswith("|")]
    ends = [b for _, a, b in p.get("spans") or [] if a is not None and s <= a < e]
    cut_mid = any(b < e and src[b:b + 1] not in ("\n", "") for b in ends)
    return not rows or rows[0] != head or cut_mid or any(len(_PIPE.findall(r)) != len(_PIPE.findall(head)) for r in rows)


def split_across(unit: dict, pieces: list[dict], els: dict, count) -> bool:
    """한도 안인 요소(항 · 항목 · 수식)가 어느 한 조각에도 통째로 안 들고 여러 조각에 나뉨"""
    limit = unit.get("piece_size") or 0  # 조각 크기보다 긴 요소는 나뉘어도 됨 · 표는 표 검사로
    for ref, s, e in unit.get("spans") or []:
        el = els.get(ref)
        if not el or el["label"] in mixed.TABLES or (el["label"] != "formula" and (unit["content_kind"] not in BOUNDED or count(el.get("text") or "") > limit)):
            continue
        whole = any(r == ref and a <= s and b >= e for p in pieces for r, a, b in p.get("spans") or [])
        if not whole and sum(any(r == ref for r, _, _ in p.get("spans") or []) for p in pieces) > 1:
            return True
    return False


def problems(src: str, unit: dict, pieces: list[dict], els: dict, pre: list[int], count) -> list[str]:
    out = ["누락"] if missing(unit, pieces, pre) else []
    if any(p["tokens"] > (p.get("piece_size") or 0) + SLACK or p["input_tokens"] > MAX_INPUT for p in pieces):
        out.append("크기")
    if not all(placed(src, p) for p in pieces):
        out.append("위치")
    tables = {r: els[r] for r in unit.get("refs") or [] if r in els and els[r]["label"] in mixed.TABLES and els[r].get("at")}
    if any(table_bad(src, p, el) for p in pieces if p["kind"] == "table" for r, el in tables.items() if r in (p.get("refs") or [])):
        out.append("표 머리 · 행 · 열")
    if split_across(unit, pieces, els, count):
        out.append("경계")
    return out


def unit_spans(unit: dict) -> list[tuple[str, int, int]]:
    """단위의 요소 자리(같은 것 되풀이 빼고 · 차례 그대로)"""
    return list(dict.fromkeys((r, s, e) for r, s, e in unit.get("spans") or [] if s is not None))


def again(src: str, unit: dict, els: dict, t, step: int) -> tuple[list[dict], int]:
    """다시 자른 조각(part 모양)과 조각 크기 — 1 = 한 단계 작게(표는 행 묶음 반 · 글은 조각 반) · 2 = 고정 256 창"""
    sp, sec = unit_spans(unit), unit["section"]
    if step == 2:
        return [structured.make(src, w, "text", sec) for w in chunk_rules.windows(src, [(a, b) for _, a, b in sp], t)], 256
    size = (unit.get("piece_size") or chunk_rules.TABLE_WHOLE) // 2
    tab = [(a, b) for r, a, b in sp if els[r]["label"] in mixed.TABLES]
    if unit["kind"] == "table" and tab:
        size, (s, e) = max(256, size), tab[0]
        rows = chunk_rules.table_rows(src, s, e, t.count, size)
        before, after = [(a, b) for _, a, b in sp if b <= s], [(a, b) for _, a, b in sp if a >= e]
        return [structured.make(src, before + [tuple(x) for x in r["spans"]] + (after if i == len(rows) - 1 else []), "table", sec)
                for i, r in enumerate(rows)], size
    size = max(chunk_rules.SMALL, size)
    split = t.split128 if size <= chunk_rules.SMALL else t.split256
    return [structured.make(src, g, "text", sec) for g in chunk_rules.pack(src, [(a, b) for _, a, b in sp], size, split, t)], size


def recut(src: str, ui: int, unit: dict, elements: list[dict], els: dict, pre: list[int], t) -> tuple[list[dict], list[dict]]:
    """실패한 단위 하나 — (새 조각 기록, 시도 기록) · 사다리 끝에도 누락 · 크기 · 위치가 남으면 예외(문서 Fallback)"""
    tries = []
    for step, how, rule in ((1, "한 단계 작게", "K19"), (2, "블록 Fallback(고정 256)", "F3")):
        parts, size = again(src, unit, els, t, step)
        ps = [p | {"unit": ui, "section": unit["section"], "unit_size": unit.get("unit_size"), "piece_size": size, "rule": rule}
              for p in mixed.records(parts, elements, t.count)]
        bad = problems(src, unit, ps, els, pre, t.count)
        tries.append({"how": how, "size": size, "pieces": len(ps), "problems": bad})
        if not bad or (step == 2 and not set(bad) & set(HARD)):
            return ps, tries
    raise ValueError(f"단위 {ui} 부분 재청킹 뒤에도 {bad} — 문서 Fallback")


def check(run: dict, out: dict, tools, rechunk: bool) -> dict:
    """단위마다 검사 · rechunk 면 실패한 단위만 다시 자르고 out 의 조각 · 번호를 고침 → 요약(content 의 checks)"""
    src, elements = run["source_text"], run["elements"]
    els, pre = {e["ref"]: e for e in elements}, nonspace_prefix(src)
    (count, split256, cut), split128 = tools
    t = chunk_rules.Tools(count, split128, split256, cut)
    failed, fixed, examples, groups, n_bad = Counter(), Counter(), [], [], 0
    for ui, u in enumerate(out["units"]):
        ps = [out["pieces"][j] for j in u["pieces"]]
        bad = problems(src, u, ps, els, pre, count)
        failed.update(bad)
        n_bad += bool(bad)
        if bad and rechunk and (not str(u.get("rule", "")).startswith(chunk_rules.USER) or set(bad) & set(HARD)):  # 사용자 지정 단위는 구조 경고로 다시 자르지 않음
            ps, tries = recut(src, ui, u, elements, els, pre, t)
            fixed[tries[-1]["how"]] += 1
            examples += [{"unit": ui, "blocks": u.get("blocks"), "kind": u.get("content_kind"), "problems": bad, "tries": tries}][:max(0, 30 - len(examples))]
        elif bad and len(examples) < 30:
            examples.append({"unit": ui, "blocks": u.get("blocks"), "kind": u.get("content_kind"), "problems": bad})
        groups.append(ps)
    if rechunk and fixed:
        out["pieces"] = [p for g in groups for p in g]
        for i, p in enumerate(out["pieces"]):
            p["i"] = i
        k = 0
        for u, g in zip(out["units"], groups):
            u["pieces"], k = list(range(k, k + len(g))), k + len(g)
    return {"units": len(out["units"]), "failed_units": n_bad, "failed": dict(failed), "rechunk": rechunk,
            "fixed": dict(fixed), "examples": examples,
            "parsing": "파싱 문제(원본 → Docling 에서 빠진 글 · 글 없는 그림)는 재청킹 대상 아님 — quality.json 「파싱 누락」 · --repair"}
