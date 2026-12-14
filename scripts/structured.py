"""구조 가변 청킹(C4 · 조각 2 탐색) — 절 안에서 글 단위를 통째로 담고(256), 표는 통째(512 + 캡션), 수식은 앞뒤 설명과 함께(384).
계획(결과 전 고정): 내부 기록 · 입력은 run.json 의 본문 글과 요소 자리뿐(형식 · 언어 무관 · 다시 변환 없음).

실행: uv run python scripts/structured.py → 문서 폴더마다 structured.json(청크 · 조각마다 section 번호)
"""
import json

import mixed
import read_check
from messages import lab_only
from strategies_sentence import sentence_spans

TEXT, TABLE, FORMULA, HEAD, MIN_TOKENS = 256, 512, 384, 32, 10
KEY = "structured@256"
FURNITURE = {"page_header", "page_footer"}
HEADS = {"section_header", "title"}
TEXTLIKE = {"text", "list_item", "paragraph"}
BAD_HEADINGS = ("제목이 안 잡힘", "본문이 제목으로 읽힘")  # read_check 경고 — 이 문서는 제목을 무시하고 한 절로
SHORT_HEAD = 20  # 수식 바로 뒤 이 글자 이하 제목(Where: · Donde:)은 글로 봄


def units(run: dict) -> list[dict]:
    """읽는 순서의 단위 [{label, s, e, sec}] — 쪽 머리 · 꼬리와 빈 요소는 뺌, 제목에서 절 번호가 바뀜"""
    use_heads = not any(w in x for x in read_check.check(run) for w in BAD_HEADINGS)
    src, out, sec = run["source_text"], [], 0
    for e in run["elements"]:
        if e["label"] in FURNITURE or not e.get("at") or not src[e["at"][0]:e["at"][1]].strip():
            continue
        s, t = e["at"]
        label = e["label"]
        if label in HEADS and out and out[-1]["label"] == "formula" and len(src[s:t].strip("# ").strip()) <= SHORT_HEAD:
            label = "text"
        elif label in HEADS and use_heads:
            sec += 1
        out.append({"label": label, "s": s, "e": t, "sec": sec})
    return out


def make(src: str, spans: list[tuple[int, int]], kind: str, sec: int) -> dict:
    """조각 — 글은 자리 글을 이음, 자리가 이어져 있으면 at 도"""
    joined = all(0 <= b[0] - a[1] <= 2 for a, b in zip(spans, spans[1:]))  # 거꾸로(표 뒤 캡션을 앞에) · 겹친 자리는 at 없음 — spans 로만(A7 진단)
    return {"text": "\n\n".join(src[a:b] for a, b in spans), "at": (spans[0][0], spans[-1][1]) if joined else None,
            "spans": list(spans), "kind": kind, "sec": sec}


def text_pieces(src: str, u: dict, count, split, cut, limit: int = TEXT) -> list[list[tuple[int, int]]]:
    """글 단위 하나 → 자리 목록들. limit(256) 이하면 통째, 넘으면 문장 경계로 담고 문장 하나가 넘으면 Recursive. 목록 항목은 둘째 조각부터 첫 문장 머리"""
    s, e = u["s"], u["e"]
    if count(src[s:e]) <= limit:
        return [[(s, e)]]
    groups, cur = [], []
    for a, b in sentence_spans(src[s:e], s):
        if count(src[a:b]) > limit:
            groups += ([cur] if cur else []) + [p["spans"] for p in mixed.text_parts(src, a, b, split) if p["spans"]]
            cur = []
            continue
        if cur and count(src[cur[0][0]:b]) > limit:
            groups.append(cur)
            cur = []
        cur.append((a, b))
    groups += [cur] if cur else []
    out = [[(g[0][0], g[-1][1])] for g in groups]
    if u["label"] == "list_item" and len(out) > 1:
        a0, b0 = sentence_spans(src[s:e], s)[0]
        head = (a0, a0 + cut(src[a0:b0], HEAD))
        out = out[:1] + [[head] + sp for sp in out[1:]]
    return out


def pack(src: str, pieces: list[list[tuple[int, int]]], count, limit: int = TEXT) -> list[list[tuple[int, int]]]:
    """한 절의 글 조각들을 앞에서부터 limit(TEXT) 토큰까지 담음(조각은 쪼개지 않음)"""
    out = []
    for sp in pieces:
        if out and count("\n\n".join(src[a:b] for a, b in out[-1] + sp)) <= limit:
            out[-1] = out[-1] + sp
        else:
            out.append(list(sp))
    return out


def formula_group(src: str, us: list[dict], i: int, prev: dict | None, count) -> tuple[list[tuple[int, int]], int, bool]:
    """수식 묶음 자리 · 다음 번호 · 앞 글 단위를 썼나. 앞 글 단위 → 수식 → 이어지는 수식 · 글을 FORMULA 토큰까지"""
    spans = [(us[i]["s"], us[i]["e"])]
    size = lambda sp: count("\n\n".join(src[a:b] for a, b in sp))
    used_prev = bool(prev) and size([(prev["s"], prev["e"])] + spans) <= FORMULA and size(spans) <= FORMULA
    if used_prev:
        spans = [(prev["s"], prev["e"])] + spans
    j = i + 1
    while size(spans) <= FORMULA and j < len(us) and us[j]["sec"] == us[i]["sec"] and us[j]["label"] in TEXTLIKE | {"formula"}:
        if size(spans + [(us[j]["s"], us[j]["e"])]) > FORMULA:
            break
        spans.append((us[j]["s"], us[j]["e"]))
        j += 1
    return spans, j, used_prev


def build_parts(run: dict, count, split, cut) -> list[dict]:
    """문서 → 조각들(글 · 표 · 수식) — 절을 넘지 않음"""
    src, us = run["source_text"], units(run)
    out, buf, i = [], [], 0  # buf = 이번 절에서 담기를 기다리는 글 조각(자리 목록, 단위 정보)

    def flush():
        out.extend(make(src, sp, "text", buf[0][1]["sec"]) for sp in pack(src, [p for p, _ in buf], count)) if buf else None
        buf.clear()
    while i < len(us):
        u = us[i]
        if buf and buf[-1][1]["sec"] != u["sec"]:
            flush()
        if u["label"] in mixed.TABLES:
            cap = buf.pop() if buf and buf[-1][1]["label"] == "caption" and us[i - 1] is buf[-1][1] and buf[-1][0] == [(buf[-1][1]["s"], buf[-1][1]["e"])] else None
            flush()
            for p in mixed.table_parts(src, u["s"], u["e"], count, TABLE):
                spans = ([(cap[1]["s"], cap[1]["e"])] if cap else []) + [tuple(x) for x in p["spans"]]
                out.append(make(src, spans, "table", u["sec"]))
            i += 1
        elif u["label"] == "formula":
            whole_prev = buf and buf[-1][1]["label"] in TEXTLIKE and buf[-1][0] == [(buf[-1][1]["s"], buf[-1][1]["e"])] and i and us[i - 1] is buf[-1][1]
            spans, i, used = formula_group(src, us, i, buf[-1][1] if whole_prev else None, count)
            if used:
                buf.pop()
            flush()
            out.append(make(src, spans, "formula", u["sec"]))
        else:
            buf += [(sp, u) for sp in text_pieces(src, u, count, split, cut)]
            i += 1
    flush()
    return merge_tiny(src, out, count)


def merge_tiny(src: str, parts: list[dict], count) -> list[dict]:
    """MIN_TOKENS 미만 조각은 같은 절의 앞 조각에(없으면 뒤 조각에) 붙임"""
    out = []
    for p in parts:
        if out and out[-1]["sec"] == p["sec"] and (count(p["text"]) < MIN_TOKENS or count(out[-1]["text"]) < MIN_TOKENS):
            out[-1] = make(src, out[-1]["spans"] + p["spans"], out[-1]["kind"] if count(out[-1]["text"]) >= MIN_TOKENS else p["kind"], p["sec"])
        else:
            out.append(p)
    return out


def tools():
    """(count, split · Recursive 256/32, cut(글, n) = 앞 n 토큰의 글자 수) — BGE-M3 토크나이저"""
    from transformers import AutoTokenizer

    from recursive_at import RecursiveAt, Split
    tok = AutoTokenizer.from_pretrained("BAAI/bge-m3")
    count = lambda t: len(tok(t, add_special_tokens=False)["input_ids"])
    split = Split(RecursiveAt.from_huggingface_tokenizer(tok, chunk_size=TEXT, chunk_overlap=TEXT // 8))  # 자리도 정확히(조각 K)

    def cut(text: str, n: int) -> int:
        off = tok(text, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
        return off[min(n, len(off)) - 1][1] if off else len(text)
    return count, split, cut


def build(run: dict, count, split, cut) -> dict:
    parts = build_parts(run, count, split, cut)
    chunks = mixed.records(parts, run["elements"], count)
    for c, p in zip(chunks, parts):
        c["section"] = p["sec"]
    return {"method": {"label": "구조 가변 · 절 안 글 256 · 표 512 + 캡션 · 수식 + 설명 384", "size": TEXT, "table_size": TABLE,
                       "formula_size": FORMULA}, "chunks": chunks}


def main() -> None:
    rt = lab_only("retrieval")
    count, split, cut = tools()
    for path in sorted(rt.EXP.glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        s = build(run, count, split, cut)
        (path.parent / "structured.json").write_text(json.dumps({KEY: s}, ensure_ascii=False), encoding="utf-8")
        kinds = {k: sum(c["kind"] == k for c in s["chunks"]) for k in ("text", "table", "formula")}
        print(f"{run['meta']['name'][:50]} · 청크 {len(s['chunks'])} · {kinds}")


if __name__ == "__main__":
    main()
