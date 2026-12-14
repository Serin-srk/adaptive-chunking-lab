"""숫자 표는 자르지 않는다 — 표 목록(열 · 줄 수 · 앞 3줄)만 남기고, 질문할 때 pandas 로 원본을 연다.
- CSV 는 정형(데이터)이면 표 · 글 칸이 많으면(TEXT_SHARE) 글로 보고 청킹 · 엑셀(.xlsx)은 채운 칸이 BIG 개 이상일 때만 표
- 문서 하나(pipeline.py)와 폴더(batch.py)가 같은 is_table · write 를 씀 — 넣는 길에 따라 결과가 달라지지 않게(2026-11-28)
까닭: 내부 기록 2026-11-27 「CSV 는 청킹 안 함」(영국 CSV 14개가 조각 97% · 시간 77% · 글 질문으로 찾을 일 거의 없음).
"""
import csv
import json
import unicodedata
from collections import Counter
from pathlib import Path

import pandas as pd

import current
import route
import table_search

METHOD = current.TABLE  # jobs.sqlite 의 method · meta 의 method
BIG = 10_000      # 엑셀을 표로 보낼 채운 칸 수 — 가정: 개발 묶음 엑셀은 모두 글 칸(4낱말 이상)이 11% 이하라 비율로는 안 갈림 ·
#                   1만 칸 넘는 7개(가격 · 환율 · 노드 목록)는 데이터, 나머지는 1만 칸 미만(2026-11-27 실측)


SIDE = True  # 작은 엑셀에도 데이터 시트 표 카드(규칙 C9) — 고치기 「전」 측정만 False
TEXT_SHARE = 0.3  # CSV 글 칸(4낱말 이상) 몫 — 이 이상이면 글 CSV(청킹). 실측(2026-11-28 · data/raw CSV 29개): 데이터 0~0.16 · 글(규칙정답) 0.47~0.56
TEXT_WORDS, SAMPLE_ROWS = 4, 2000  # 글 칸 = 4낱말 이상(BIG 가정과 같은 잣대) · 큰 CSV 는 앞 2,000줄만 봄


def text_share(df: pd.DataFrame) -> float:
    """비지 않은 칸 중 글 칸(TEXT_WORDS 낱말 이상) 몫"""
    cells = [str(v) for v in df.astype(str).values.ravel() if str(v) not in ("nan", "")]
    return sum(len(c.split()) >= TEXT_WORDS for c in cells) / len(cells) if cells else 0.0


def sheets(path: Path) -> dict[str, pd.DataFrame]:
    return pd.read_excel(path, sheet_name=None, header=None)


def is_table(path: Path) -> bool:
    kind = path.suffix.lower()
    if kind == ".csv":
        try:
            return text_share(read(path, SAMPLE_ROWS)) < TEXT_SHARE
        except Exception:  # pandas 가 못 읽는 CSV 는 청킹 쪽(Docling)으로 — 막히면 거기서 까닭이 남음
            return False
    if kind != ".xlsx":
        return False
    try:
        return sum(int(df.count().sum()) for df in sheets(path).values()) >= BIG
    except Exception:  # pandas 가 못 여는 엑셀은 청킹 쪽으로 — 막히면 거기서 까닭이 jobs 에 남음
        return False


def header_row(path: Path) -> int:
    """머리 줄 번호 — 앞쪽 설명 줄(NASA POWER 의 -BEGIN HEADER- 같은)을 건너뜀: 앞 500줄에서 가장 흔한 칸 수와 같은 첫 줄"""
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        counts = [len(r) for _, r in zip(range(500), csv.reader(f))]
    if not any(counts):
        return 0
    common = max(Counter(n for n in counts if n).items(), key=lambda kv: (kv[1], kv[0]))[0]  # 같은 수면 칸이 많은 쪽(설명 줄 3 · 데이터 줄 3 이 비길 때 — 2026-11-30)
    return counts.index(common)


def read(path: Path, nrows: int | None = None) -> pd.DataFrame:
    """질문할 때 쓰는 입구 — 설명 줄을 건너뛰고 읽음"""
    return pd.read_csv(path, skiprows=header_row(path), nrows=nrows, low_memory=False, encoding_errors="replace")


def describe(df: pd.DataFrame) -> dict:
    return {"rows": len(df), "columns": [{"name": str(c), "dtype": str(t)} for c, t in df.dtypes.items()],
            "head": df.head(3).astype(str).to_dict("records")}


def write(path: Path, out: Path, catalog: list[dict] | None = None, stem: str | None = None) -> dict:
    """<out>/<이름>.table.json 에 표 목록 한 장(+ 표 검색 카탈로그) · 시트마다 「표 카드」 청크 <이름>.chunks.jsonl + meta(검색이 판다스 조회로 잇게)
    — 돌려주는 값은 jobs 기록용(method · chunks = 카드 수 · cards = 카드 파일) · catalog · stem 을 주면 작은 엑셀 옆 카드(side)"""
    stem = stem or unicodedata.normalize("NFC", path.stem)
    if not catalog:
        drop_side(path, out)  # 작은 엑셀이 1만 칸을 넘게 바뀌어 표 길로 오면 옛 옆 카드는 버림
    info = {"source": str(path), "method": METHOD, "chunks": 0}
    if path.suffix.lower() == ".csv":
        info |= {"skipped_lines": header_row(path)} | describe(read(path))
    else:
        info["sheets"] = [{"name": name} | describe(df) for name, df in sheets(path).items()]
    info["catalog"] = catalog or table_search.catalog(path)
    out.mkdir(parents=True, exist_ok=True)
    for old in (out / f"{stem}.meta.json", out / f"{stem}.vectors.npy"):  # pipeline.write 와 같음 — meta 는 맨 끝 · 옛 카드 벡터는 버림(2026-11-30 S1)
        old.unlink(missing_ok=True)
    (out / f"{stem}.table.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    rows = cards(path, info["catalog"])
    (out / f"{stem}.chunks.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    selection = ({"asked": "자동", "used": METHOD, "fallback": False, "rule": "C9", "why": "작은 엑셀 — 글 조각은 그대로 · 데이터 시트 표 카드를 옆에 더함(판다스 조회)"} if catalog else
                 {"asked": "자동", "used": METHOD, "fallback": False, "rule": "C1", "why": "정형 표 파일 — 자르지 않고 표 카드 + 판다스 조회"})
    meta = {"source": unicodedata.normalize("NFC", str(path)), "doc_id": rows[0]["doc_id"] if rows else None, "method": METHOD, "chunks": len(rows),
            "table_json": f"{stem}.table.json", "selection": selection,
            "expand": {"table_lookup": True, "how": "찾은 표 카드의 시트를 판다스로 열어 질문 낱말에 맞는 행 · 열 칸을 셀 주소 · 머리 · 단위와 함께(table_search.lookup)"},
            "plan": route.record(None, selection, {}, None, f"표 목록({selection['rule']})")}
    (out / f"{stem}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return info | {"chunks": len(rows), "cards": str(out / f"{stem}.chunks.jsonl") if rows else None}


def side_stem(path: Path) -> str:
    return f"{unicodedata.normalize('NFC', path.stem)}.tables"


def drop_side(path: Path, out: Path) -> None:
    for end in (".chunks.jsonl", ".meta.json", ".table.json", ".vectors.npy"):
        (out / f"{side_stem(path)}{end}").unlink(missing_ok=True)


def side(path: Path, out: Path) -> dict | None:
    """작은 엑셀(청킹 길)에 데이터 시트 표 카드를 옆 문서 <이름>.tables.* 로(규칙 C9 · 내부 기록) — 글 조각은 그대로 · 카드가 없으면 옛 옆 문서도 지우고 None"""
    if path.suffix.lower() != ".xlsx":
        return None
    drop_side(path, out)
    if not SIDE:
        return None
    try:
        catalog = [t for t in table_search.catalog(path) if t["table"] and t["sheet_type"] == "data"]
    except Exception as e:  # pandas 가 못 여는 엑셀 — 글 조각만(까닭은 meta 의 table_cards)
        return {"error": f"{type(e).__name__}: {e}"[:300]}
    if not catalog:
        return None
    info = write(path, out, catalog, side_stem(path))
    return {"file": f"{side_stem(path)}.chunks.jsonl", "cards": info["chunks"], "rule": "C9"}


def cards(path: Path, catalog: list[dict]) -> list[dict]:
    """표마다 카드 한 줄(시트 안 쌓인 표는 따로 · loc 의 table = 시트 안 표 번호) — 다른 청크 줄과 같은 칸(조각 A) · loc 은 시트 · 칸 범위 · 머리 줄 · 열"""
    from chunk_records import doc_fields
    base, out = doc_fields(path, METHOD), []
    for t in (t for t in catalog if t["table"]):
        body = table_search.card_text(path.name, t)
        out.append(base | {"id": len(out), "embed": body, "send": body, "tokens": count(body), "headings": [t["sheet"]], "refs": [], "pages": [],
                           "kind": "table_card", "labels": ["table"], "at": None, "ai_edited": False,
                           "loc": {"sheets": [t["sheet"]], "table": t["part"], "sheet_type": t["sheet_type"], "cells": [t["range"]], "header_rows": t["header_rows"],
                                   "columns": [f"{c['letter']} {c['name']}" for c in t["columns"]], "units": t["units"]}})
    return out


_TOK = []


def count(text: str) -> int:
    """BGE-M3 토큰 수(파이프라인과 같은 토크나이저 · 처음 한 번만 읽음)"""
    if not _TOK:
        from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
        from strategies import SEMANTIC_MODEL  # = pipeline.TOKENIZER (엔진 쪽 · 2026-12-13)
        _TOK.append(HuggingFaceTokenizer.from_pretrained(SEMANTIC_MODEL))
    return _TOK[0].count_tokens(text)
