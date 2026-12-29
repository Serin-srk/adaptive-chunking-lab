"""결과 화면 「어떻게 찾나」 — 계산은 여기서만(화면 viewer/result.js 는 그리기만).
리트리버: 실제 검색 길 그대로(search.exact_order + search.assemble · 2,000토큰이 찰 때까지 · 넘치면 건너뜀).
「얼마나 잘 찾나」(시험지 있는 문서만)는 실험실 전용 result_exam — 있으면 부름.
"""
from pathlib import Path

import search

RETRIEVER = ["질문을 청크와 같은 임베딩 모델로 벡터로 바꿈", "모든 조각과 코사인 유사도 — 가까운 순서대로",
             "찾은 조각마다 넘길 글을 넓힘(아래 「넓히기」)", f"순위대로 {search.BUDGET:,}토큰까지 넘김 — 넘치는 묶음은 건너뛰고 다음 순위"]


def model_of(meta_path: Path) -> str:
    """이 문서 벡터를 만든 임베딩 모델 — 결과 폴더(위로 올라가며)의 embed.json(batch) · 없으면 벡터가 있으면 BGE-M3(옛 결과) · 없으면 안 함(R4 #17)"""
    import json

    import pipeline
    for up in meta_path.parents:
        if (f := up / "embed.json").is_file():
            model = json.loads(f.read_text(encoding="utf-8")).get("model")
            return "없음(청킹만)" if model == "none" else model
    vec = meta_path.with_name(meta_path.name.replace(".meta.json", ".vectors.npy"))
    return pipeline.TOKENIZER if vec.exists() else "안 함(청킹만 — batch 가 벡터를 만듦)"


def widen(meta: dict) -> str:
    """찾은 조각에 무엇을 붙여 넘기나 — meta.expand 의 설명에서 사람이 읽을 앞부분만(파일 · 코드 이름은 뺌)"""
    how = meta.get("expand") or {}
    if how.get("how"):
        return how["how"].split(" — ")[0]
    return f"앞뒤 조각 {how['neighbors']}개씩" if how.get("neighbors") else "넓히지 않음 — 찾은 조각만"


def build(meta_path: Path, meta: dict, rows: list[dict], embed) -> dict:
    """결과 run.json 의 search 칸 — embed 는 retrieval.Embedder 를 부르는 함수(시험지가 있을 때만 모델을 읽음)"""
    titled = ["벡터를 만들 때 청크 앞에 문서 제목과 가까운 소제목을 붙임(넘기는 글은 그대로)"] if meta.get("search_title") else []
    out = {"retriever": titled + RETRIEVER, "widen": widen(meta),
           "model": model_of(meta_path), "k": 5, "budget": search.BUDGET}  # k = Hit · MRR 을 세는 순위(retrieval.K)
    try:  # 시험지 채점은 실험실에만 있는 result_exam(공개판에는 없음 — 시험지도 없음)
        import result_exam
    except ImportError:
        return out | {"exam": None}
    return out | {"exam": result_exam.measure(meta_path, meta, rows, embed)}
