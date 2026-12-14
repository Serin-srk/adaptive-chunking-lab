"""섞은 방식(7단계 추가 · 2026-11-27 사용자 예외 허락) — 표는 표 하나를 통째로 한 조각(TABLE_SIZE 넘으면 행 묶음 ·
머리 두 줄 반복 · 행은 안 자름), 표 밖 글은 Recursive 128/16. 계획: 내부 기록 「추가」.

입력은 본문 글(run.json `source_text`)과 표 요소 자리뿐 — 형식 무관 · Docling 없음 · 다시 변환 없음.
실행: uv run python scripts/mixed.py   → 문서 폴더마다 mixed.json(청크) → neighbors.py 가 +0 · +1 로 잼
이기면 그때 strategies.py 에 정식 방식으로 넣는다(파이프라인용).
"""
import json
import re

from messages import lab_only
from source_map import locate  # 글 자리 찾기만(순수 함수) — 변환은 안 함

TEXT_SIZE, OVERLAP, TABLE_SIZE = 128, 16, 512
KEY, KEY2 = "mixed@128", "mixed2@128"  # mixed2 = 짧은 조각 합치기 + 표 임베딩 글 줄이기(내부 기록)
MIN_TOKENS = 10  # 이보다 짧은 글 조각은 옆 글 조각에 붙임 — 어느 질문에나 위로 오는 것을 막으려고
TABLES = {"table", "document_index"}  # 본문 글에 Markdown 표로 들어가는 요소(evidence.TABLES 와 같음)


def line_spans(text: str, s: int, e: int) -> list[tuple[int, int]]:
    """text[s:e] 의 줄마다 (시작, 끝) — 표 Markdown 의 행 자리"""
    out, pos = [], s
    for line in text[s:e].split("\n"):
        out.append((pos, pos + len(line)))
        pos += len(line) + 1
    return out


def table_parts(text: str, s: int, e: int, count, size: int = TABLE_SIZE) -> list[dict]:
    """표 하나 → 조각들. 한도 안이면 통째, 넘으면 행 묶음(머리 두 줄 반복). 자리는 머리 + 그 행들(spans)"""
    lines = line_spans(text, s, e)
    if count(text[s:e]) <= size or len(lines) <= 3:
        return [{"text": text[s:e], "at": (s, e), "spans": [(s, e)], "kind": "table"}]
    head, body = lines[:2], lines[2:]
    head_text = "\n".join(text[a:b] for a, b in head)
    groups, cur = [], []
    for row in body:
        if cur and count(head_text + "\n" + "\n".join(text[a:b] for a, b in cur + [row])) > size:
            groups.append(cur)
            cur = []
        cur.append(row)
    groups.append(cur)
    return [{"text": head_text + "\n" + "\n".join(text[a:b] for a, b in g), "at": None,
             "spans": [(head[0][0], head[-1][1]), (g[0][0], g[-1][1])], "kind": "table"} for g in groups]


def text_parts(text: str, s: int, e: int, split) -> list[dict]:
    """표 밖 글 text[s:e] 를 split 으로 자르고 자리를 찾는다(Recursive 조각은 원문 부분 글 · 겹침은 차례대로 ·
    같은 글이 되풀이돼도 앞 조각 안으로 되돌아가지 않게 — source_map.locate, 조각 K)"""
    seg = text[s:e]
    ats = split.cuts(seg) if hasattr(split, "cuts") else None  # 자르는 쪽이 자리를 알면 그대로(recursive_at.Split)
    pieces = [seg[a:b] for a, b in ats] if ats is not None else split(seg)
    out = []
    for piece, at in zip(pieces, ats if ats is not None else locate(pieces, seg)):
        at = (s + at[0], s + at[1]) if at else None
        out.append({"text": piece, "at": at, "spans": [at] if at else [], "kind": "text"})
    return out


def picture_parts(text: str, s: int, e: int, split, count) -> list[dict]:
    """그림 설명 하나 → 한도 안이면 통째 한 조각, 넘으면 글처럼 split(9단계 예외 E3)"""
    if count(text[s:e]) <= TABLE_SIZE:
        return [{"text": text[s:e], "at": (s, e), "spans": [(s, e)], "kind": "picture"}]
    return [p | {"kind": "picture"} for p in text_parts(text, s, e, split) if p["text"].strip()]


def mixed_parts(text: str, tables: list[tuple[int, int]], split, count, pictures: list[tuple[int, int]] = ()) -> list[dict]:
    """본문 글 + 표 자리(+ 그림 설명 자리) → 읽는 순서대로 조각들(글은 split, 표는 table_parts, 그림은 picture_parts)"""
    out, pos = [], 0
    units = sorted([(s, e, "table") for s, e in tables] + [(s, e, "picture") for s, e in pictures])
    for s, e, kind in units + [(len(text), len(text), "table")]:
        if kind == "picture":
            s = max(s, pos)  # 표와 겹친 그림 자리는 표에 이미 들어감 — 표는 예전 그대로(① 조각이 안 바뀌게)
        if s > pos:
            out += [p for p in text_parts(text, pos, s, split) if p["text"].strip()]
        if e > s and (kind == "table" or text[s:e].strip()):
            out += table_parts(text, s, e, count) if kind == "table" else picture_parts(text, s, e, split, count)
        pos = max(pos, e)
    return out


def compact(text: str) -> str:
    """표 Markdown 의 칸 채움을 줄인 임베딩 글 — 공백 2칸 이상 → 1칸, ---- 이상 → ---"""
    return re.sub(r"[ \t]{2,}", " ", re.sub(r"-{4,}", "---", text))


def merge_tiny(parts: list[dict], text: str, count) -> list[dict]:
    """글 조각이 MIN_TOKENS 미만이면 바로 앞 글 조각에 붙임(앞이 짧으면 뒤를 앞에) — 둘 다 글 · 원문 자리가 있을 때만, 표는 그대로"""
    out = []
    for p in parts:
        prev = out[-1] if out else None
        joinable = prev and p["kind"] == prev["kind"] == "text" and p["at"] and prev["at"] and p["at"][0] <= prev["at"][1] + 4
        if joinable and (count(p["text"]) < MIN_TOKENS or count(prev["text"]) < MIN_TOKENS):
            a, b = prev["at"][0], max(prev["at"][1], p["at"][1])
            out[-1] = {"text": text[a:b], "at": (a, b), "spans": [(a, b)], "kind": "text"}
        else:
            out.append(p)
    return out


def records(parts: list[dict], elements: list[dict], count, compact_tables: bool = False) -> list[dict]:
    """조각 → retrieval 이 읽는 청크 기록(text · context · tokens · input_tokens · at · spans[요소, 시작, 끝] · refs)"""
    placed = [e for e in elements if e.get("at")]
    out = []
    for i, p in enumerate(parts):
        spans = [[el["ref"], max(a, el["at"][0]), min(b, el["at"][1])] for a, b in p["spans"] for el in placed
                 if a < el["at"][1] and el["at"][0] < b]
        tokens = count(p["text"])
        context = compact(p["text"]) if compact_tables and p.get("kind") == "table" else p["text"]
        out.append({"i": i, "text": p["text"], "context": context, "tokens": tokens, "input_tokens": count(context) + 2,
                    "at": list(p["at"]) if p["at"] else None, "spans": spans, "refs": list(dict.fromkeys(s[0] for s in spans)),
                    "parent": None, "kind": p.get("kind", "text")})
    return out


def build(run: dict, split, count, pictures: bool = False, fix: bool = False) -> dict:
    """pictures=True 면 그림 설명도 통째 한 조각(9단계 예외 E3 · 「mixed_fig」) · fix=True 면 짧은 조각 합치기 + 표 임베딩 글 줄이기(mixed2)"""
    spans = lambda labels: [tuple(e["at"]) for e in run["elements"] if e["label"] in labels and e.get("at")]
    parts = mixed_parts(run["source_text"], spans(TABLES), split, count, spans({"picture"}) if pictures else ())
    if fix:
        parts = merge_tiny(parts, run["source_text"], count)
    return {"method": {"label": "섞음 · 표 통째 + Recursive 128" + (" · 그림 통째" if pictures else "") + (" · 짧은 조각 합침 · 표 임베딩 줄임" if fix else ""),
                       "size": TEXT_SIZE, "table_size": TABLE_SIZE}, "chunks": records(parts, run["elements"], count, compact_tables=fix)}


def tools():
    """(split, count) — BGE-M3 토크나이저로 Recursive 128/16 자르기와 토큰 세기"""
    from transformers import AutoTokenizer

    from recursive_at import RecursiveAt, Split
    tok = AutoTokenizer.from_pretrained("BAAI/bge-m3")
    split = Split(RecursiveAt.from_huggingface_tokenizer(tok, chunk_size=TEXT_SIZE, chunk_overlap=OVERLAP))  # 자리도 정확히(조각 K)
    return split, lambda t: len(tok(t, add_special_tokens=False)["input_ids"])


def main() -> None:
    rt = lab_only("retrieval")
    split, count = tools()
    for path in sorted(rt.EXP.glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        s = build(run, split, count)
        (path.parent / "mixed.json").write_text(json.dumps({KEY: s, KEY2: build(run, split, count, fix=True)}, ensure_ascii=False), encoding="utf-8")
        print(f"{run['meta']['name'][:50]} · 청크 {len(s['chunks'])} · 표 조각 {sum(c['at'] is None or '|' in c['text'][:2] for c in s['chunks'])}")


if __name__ == "__main__":
    main()
