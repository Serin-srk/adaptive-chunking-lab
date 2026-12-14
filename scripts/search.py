"""검색 — batch.py 결과 폴더의 모든 문서에서 질문에 맞는 조각을 찾는다(기본 전수 비교 · 선택 Chroma — 조립은 같음).

실행: uv run python scripts/search.py "<질문>" [--out <결과 폴더>] [-k 5] [--rerank <재정렬 모델>] [--chroma <Chroma 폴더> [--where '<JSON>']]
- 질문 · 조각 모두 결과 폴더의 임베딩 모델(처음 고른 설정 · batch.py --embed · 기본 BGE-M3 · 내 함수도 · 정규화) — 점수 = 코사인
- --rerank <허깅페이스 이름>: 1차 위 30개만 그 재정렬 모델(cross-encoder)로 다시 줄 세움 · 나머지 그대로 · 기본은 안 함(2026-12-13)
- 문서 meta 의 expand(섞음)이면 찾은 조각의 앞뒤 한 조각씩 붙여 넘김 · 두 층이면 단위 파일로 조립(단위 핵심 + 같은 절 384까지 · `layered.assembler`)
  — 단위 파일이 없으면 찾은 조각 하나만(경고)
- 넘기는 글은 2,000토큰까지 · 넘치는 묶음은 건너뜀(자르지 않음) — 평가 규칙 ①과 같음
shortcut: 모든 벡터를 메모리에 올려 전수 비교 — 커지면 `--chroma <폴더>`(store.py · 조각 E · 같은 조립) · 메타 필터는 --chroma 와 함께 --where
"""
import argparse
import json
from pathlib import Path

import numpy as np

import batch
import card_rank
import layered
from messages import t
import rerank
import store_schema

BUDGET = 2000
KEEP = 3  # 옆 카드 코사인 1위가 그 파일 조각 · 카드 중 이 자리 안이면 날짜 세밀도로 바꾸지 않음 — 코사인이 이미 확신(v8 Main Table 변화율 1 · 2째) · 3 은 v8 만 보고 정함(small-xlsx-2 · 개발 · 판정은 v9)
DEMOTE = 0.05  # 데이터가 아닌 시트(목차 · 안내 · 숨김 — sheet_kind)의 표 카드는 이만큼 낮은 점수로 줄 세움(빼지는 않음) — v1 · v2 로 정함(2026-12-01 표 검색 2차)


def ident(d: dict) -> str:
    """문서를 가르는 값 — 결과 폴더 안 상대 경로(key · 하위 폴더 · 이름이 같은 다른 문서도 따로) · 없으면 이름"""
    return d.get("key") or d["name"]


def load(out: Path) -> list[dict]:
    """벡터가 있는 문서마다 {name, meta, rows, vectors}"""
    return [d | {"key": store_schema.doc_key(out, m.with_name(m.name.replace(".meta.json", store_schema.SUFFIX)))}
            for m in sorted(out.rglob("*.meta.json")) if (d := load_one(m))]


def load_one(m: Path, with_vectors: bool = True) -> dict | None:
    """문서 하나 {name, meta, rows, vectors, around} — 청크 · 벡터 파일이 없으면 None(Chroma 검색은 벡터 없이 · with_vectors=False)"""
    vec = m.with_name(m.name.replace(".meta.json", ".vectors.npy"))
    chunks = m.with_name(m.name.replace(".meta.json", ".chunks.jsonl"))
    if (with_vectors and not vec.exists()) or not chunks.exists():
        return None
    rows = [json.loads(x) for x in chunks.read_text(encoding="utf-8").splitlines() if x.strip()]
    meta = json.loads(m.read_text(encoding="utf-8"))
    return {"name": m.name.removesuffix(".meta.json"), "meta": meta, "rows": rows, "vectors": np.load(vec) if with_vectors else None,
            "around": assembler(m, meta, rows)}


def assembler(meta_path: Path, meta: dict, rows: list[dict]):
    """두 층 문서면 around(i) · 아니면 None(앞뒤 neighbors 로)"""
    how = meta.get("expand") or {}
    if how.get("assemble") != "layered":
        return None
    units = meta_path.with_name(how.get("units") or "")
    if not how.get("units") or not units.is_file():
        print(t("no_units", name=meta_path.name))
        return lambda i: [i]
    return layered.assembler([json.loads(x) for x in units.read_text(encoding="utf-8").splitlines() if x.strip()], rows)


def window(doc: dict, i: int) -> list[int]:
    if doc.get("around"):
        return doc["around"](i)
    n = (doc["meta"].get("expand") or {}).get("neighbors", 0)
    return list(range(max(0, i - n), min(len(doc["rows"]), i + n + 1)))


def search(query: str, docs: list[dict], embed, k: int | None = None, budget: int = BUDGET, scorer=None) -> list[dict]:
    """점수 순으로 내려가며 묶음(찾은 조각 + 앞뒤)을 예산까지(k 를 주면 묶음 k 개에서도 멈춤) — 이미 넘긴 조각은 다시 안 셈 · 넘치는 묶음은 건너뜀"""
    return assemble(exact_order(np.asarray(embed([query])[0], dtype=np.float32), docs), k, budget, query, scorer)


def rerank_top(order, query: str, scorer) -> list[tuple[dict, int, float]]:
    """점수 순 위 TOP 개만 scorer(질문, 글들) 점수로 다시 — 2 + (점수 − 최저)라 나머지 코사인(≤ 1)보다 늘 위 · 나머지 순서 그대로"""
    order = sorted(order, key=lambda t: -t[2])
    top = order[:rerank.TOP]
    if not top:
        return order
    s = np.asarray(scorer(query, [d["rows"][i]["embed"] for d, i, _ in top]), dtype=np.float32)
    return sorted([(d, i, 2 + float(x - s.min())) for (d, i, _), x in zip(top, s)], key=lambda t: -t[2]) + order[rerank.TOP:]


def exact_order(qv: np.ndarray, docs: list[dict]) -> list[tuple[dict, int, float]]:
    """전수 코사인 — (문서, 청크 번호, 점수) 점수 순"""
    places = [(d, i) for d in docs for i in range(len(d["rows"])) if len(d["vectors"])]
    if not places:
        return []
    scores = np.concatenate([d["vectors"] @ qv for d in docs if len(d["vectors"])])
    return [(*places[j], float(scores[j])) for j in np.argsort(-scores)]


def table_text(d: dict, i: int, query: str | None) -> tuple[str, int, list]:
    """표 카드(표 검색 · 2026-11-30) — 카드 + 그 시트에서 질문에 맞는 행 · 열 칸(셀 주소 · 머리 · 단위 · 판다스) · 원본이 없으면 카드만"""
    import table_search
    import tables
    row = d["rows"][i]
    src = Path(d["meta"]["source"])
    if not query or not src.is_file():
        return row["send"], row["tokens"], []
    got = table_search.lookup(src, row["loc"]["sheets"][0], query, row["loc"].get("table", 0))
    head = row["send"].split("\n")[0] if got["cells"] else row["send"]  # 칸을 찾았으면 카드 첫 줄(파일 · 시트 · 제목)만 — 긴 열 · 행 목록이 예산(2,000)을 먹어 다른 표가 빠졌음(2026-12-01)
    text = head + "\n" + got["text"]
    return text, tables.count(text), got["cells"]


def assemble(order, k: int | None = None, budget: int = BUDGET, query: str | None = None, scorer=None) -> list[dict]:
    """점수 순 (문서, 청크 번호, 점수)를 묶음(찾은 조각 + 앞뒤 · 두 층 단위 · 표 카드면 판다스 조회)으로 — Exact · Chroma 가 같이 씀
    기본은 예산이 찰 때까지(평가 규칙 ① 운영 조건 · decisions 2026-11-25 — 2026-12-03 전엔 묶음 5개에서 멈춰 측정과 달랐음)"""
    if scorer and query:
        order = rerank_top(order, query, scorer)
    seen, used, hits, files = set(), 0, [], set()
    base = lambda t: t[2] - DEMOTE * (t[0]["rows"][t[1]].get("loc", {}).get("sheet_type", "data") != "data")  # noqa: E731
    order = card_rank.rerank(sorted(order, key=lambda t: -base(t)), query, base)  # 안정 정렬 — 나머지 순서는 그대로 · 표 카드끼리만 표 안 낱말 · 날짜로 다시(2026-12-03)
    cards, queue, picked = side_cards(order, query), list(order), set()
    while queue:
        d, i, score = queue.pop(0)
        src = d["meta"].get("source")
        if src in cards and src not in files:  # 파일마다 질문당 한 장 · 그 파일이 처음 나온 자리(글 조각이면 바로 뒤) — 카드 점수가 글 조각보다 늘 낮아 예산 안에 거의 못 들었음(small-xlsx-2 · v7)
            files.add(src)
            if is_side(d):
                d, i, score = cards[src]
            else:
                queue.insert(0, cards[src])
                picked.add((ident(cards[src][0]), cards[src][1]))
        elif is_side(d) and (ident(d), i) not in picked:
            continue
        new = [x for x in window(d, i) if (ident(d), x) not in seen]
        if not new:
            continue
        is_table = (d["meta"].get("expand") or {}).get("table_lookup")
        text, tokens, cells = table_text(d, i, query) if is_table else ("\n".join(d["rows"][x]["send"] for x in new), sum(d["rows"][x]["tokens"] for x in new), [])
        if used + tokens > budget:  # 끌어온 옆 카드도 그대로 둠 — 카드를 빼고 같은 파일 글 조각을 넣던 「양보」(small-xlsx-2)는 값 없는 글 조각이 정답 카드를 밀어내 뺌(side-card-give-way)
            continue
        seen |= {(ident(d), x) for x in new}
        used += tokens
        hits.append({"doc": d["name"], "key": d.get("key"), "id": d["rows"][i]["id"], "pieces": new, "score": round(float(score), 4), "tokens": tokens,
                     "pages": sorted({p for x in new for p in d["rows"][x]["pages"]}), "text": text} | ({"cells": cells} if is_table else {}))
        if k and len(hits) == k:
            break
    return hits


def side_cards(order, query: str | None) -> dict:
    """작은 엑셀 옆 표 카드(C9) — 원본 파일마다 넘길 한 장: 코사인 1위 카드가 그 파일 조각 · 카드 중 KEEP 자리 안이면 그것 · 아니면 날짜 세밀도로(card_rank.pick_side)"""
    sides, first, n = {}, {}, {}
    for t in order:
        src = t[0]["meta"].get("source")
        if is_side(t[0]):
            sides.setdefault(src, []).append(t)
            first.setdefault(src, n.get(src, 0))
        n[src] = n.get(src, 0) + 1
    return {src: c[0] if first[src] < KEEP else card_rank.pick_side(c, query) for src, c in sides.items()}


def is_side(d: dict) -> bool:
    return (d["meta"].get("selection") or {}).get("rule") == "C9"


def chroma_search(query: str, out: Path, db: Path, embed, k: int | None = None, budget: int = BUDGET, filters: dict | None = None, n: int | None = None,
                  scorer=None) -> list[dict]:
    """Chroma 로 후보를 찾고(우리 BGE-M3 질문 벡터 · 메타 필터) 조립은 Exact 와 같은 assemble — 글 · 단위는 결과 폴더 JSONL 에서"""
    import store
    col, con = store.open_store(db)
    try:
        found = store.query(col, con, embed([query])[0], n or max(50, (k or 10) * 10), filters)  # shortcut: 후보 100개까지 — 아주 짧은 조각이 많아 2,000을 못 채우면 n 을 키움
    finally:
        con.close()
    docs, order = {}, []
    for key, i, score in found:
        if key not in docs:
            docs[key] = load_one(out / f"{key}.meta.json", with_vectors=False)
            if docs[key] is not None:
                docs[key]["key"] = key
        if docs[key] is not None and i < len(docs[key]["rows"]):
            order.append((docs[key], i, score))
    return assemble(order, k, budget, query, scorer)


def main() -> None:
    ap = argparse.ArgumentParser(description=t("d_search"))
    ap.add_argument("query")
    ap.add_argument("--out", type=Path, default=batch.OUT)
    ap.add_argument("-k", type=int, help=t("k"))
    ap.add_argument("--chroma", type=Path, help=t("s_chroma"))
    ap.add_argument("--rerank", help=t("rerank"))
    ap.add_argument("--where", type=json.loads, help=t("where"))
    a = ap.parse_args()
    import embedder
    model = batch.embed_model(a.out)  # 벡터를 만든 모델과 같은 모델로 질문을 임베딩(다르면 점수가 뜻이 없음)
    if a.chroma and model != batch.pipeline.TOKENIZER:
        raise SystemExit(t("chroma_bge_search", model=model))
    embed, scorer = embedder.Embedder(model), (rerank.Cross(a.rerank) if a.rerank else None)
    if a.chroma:
        hits = chroma_search(a.query, a.out, a.chroma, embed, a.k, filters=a.where, scorer=scorer)
    else:
        if a.where:
            raise SystemExit(t("where_needs_chroma"))
        docs = load(a.out)
        if not docs:
            raise SystemExit(t("nothing_to_search", out=a.out))
        hits = search(a.query, docs, embed, a.k, scorer=scorer)
    for n, h in enumerate(hits, 1):
        print(t("hit", n=n, doc=h.get("key") or h["doc"], pages=h["pages"] or "-", score=h["score"], tokens=h["tokens"], text=h["text"][:300].replace(chr(10), " ")))


if __name__ == "__main__":
    main()
