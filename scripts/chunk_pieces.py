"""적응형 자르기의 바탕 도구 — 블록 자리 · 이어 붙이기 · 긴 자리 나누기 · 경계 그대로 담기 · 문장 평균(chunk_rules.py 에서 나눔 · 2026-12-13 공개 전 검수 — 파일 300줄)"""
from collections import namedtuple

import mixed
from strategies_sentence import sentence_spans

Tools = namedtuple("Tools", "count split128 split256 cut size", defaults=({},))  # size = 사용자 지정(user_content.normalize)


def spans_of(b: dict) -> list[tuple[int, int]]:
    return [tuple(p["at"]) for p in b["parts"] if p["at"]]



def joined(src: str, spans) -> str:
    return "\n\n".join(src[a:b] for a, b in spans)



def unit(whole: dict, pieces: list[dict], kind: str, size: int | None, piece: int, rule: str) -> dict:
    return {"part": whole, "pieces": pieces, "kind": kind, "unit_size": size, "piece_size": piece, "rule": rule}



def split_long(src: str, spans, limit: int, split, t: Tools) -> list[tuple[int, int]]:
    """한도보다 긴 자리는 split(Recursive)으로 나눈 자리들로"""
    out = []
    for a, b in spans:
        out += [tuple(p["spans"][0]) for p in mixed.text_parts(src, a, b, split) if p["spans"] and p["text"].strip()] \
            if t.count(src[a:b]) > limit else [(a, b)]
    return out



def pack(src: str, spans, limit: int, split, t: Tools, head=None, head_from: int = 1) -> list[list[tuple[int, int]]]:
    """자리를 경계 그대로 limit 토큰까지 담음(긴 자리는 먼저 나눔) · head 가 있으면 head_from 번째 묶음부터 앞에 붙임(조 머리)"""
    groups, cur = [], []
    for sp in split_long(src, spans, limit, split, t):
        if cur and t.count(joined(src, cur + [sp])) > limit:
            groups.append(cur)
            cur = []
        cur.append(sp)
    groups += [cur] if cur else []
    return [g if i < head_from or not head or g[0][0] <= head[0] else [head] + g for i, g in enumerate(groups)]



def mean_sentence(src: str, spans, t: Tools) -> float:
    lens = [t.count(src[a:b]) for s, e in spans for a, b in sentence_spans(src[s:e], s)]
    return sum(lens) / len(lens) if lens else 0.0
