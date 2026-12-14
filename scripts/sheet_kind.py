"""시트 유형 — 데이터 · 목차 · 안내 · 숨김(표 검색 2차 · 2026-12-01 · 내부 기록 요구 1)
검색은 데이터가 아닌 시트의 표 카드를 빼지 않고 뒤로 보냄(search.DEMOTE) — 목차 · 주석에도 단위 · 설명이 있음.
순서: 숨김 상태(openpyxl sheet_state) → 숨김 · 보통 표(숫자 행) → 데이터 · 이름(Cover · Contents · Notes …) → 목차/안내
      · 느슨한 표: 첫 열 칸의 30% 이상이 이 통합 문서의 시트 이름 → 목차 · 채운 칸 글 길이 중앙값 > 40 → 안내 · 나머지 → 데이터(노드 목록 · 날짜 + 값)
"""
import re
from statistics import median

import openpyxl

import table_search as ts

CONTENTS = re.compile(r"\s*(?:contents|table of contents|index|inicio|índice|indice|목차)\b", re.I)
NOTES = re.compile(r"\s*(?:cover|notes?|commentary|readme|about|metadata|definitions|notas|portada|표지|주석|안내|설명|일러두기)\b", re.I)
NAME_SHARE, LONG_TEXT = 0.3, 40


def hidden(path) -> set[str]:
    """숨긴 시트 이름(hidden · veryHidden) — CSV 는 없음"""
    if str(path).lower().endswith(".csv"):
        return set()
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return {ts.text(ws.title) for ws in wb.worksheets if ws.sheet_state != "visible"}
    finally:
        wb.close()


def kind(name: str, df, found: list[dict], names: set[str], hide: set[str]) -> str:
    """data · contents · notes · hidden"""
    if ts.text(name) in hide:
        return "hidden"
    if any(not s.get("loose") for s in found):
        return "data"
    if CONTENTS.match(name):
        return "contents"
    if NOTES.match(name):
        return "notes"
    first = next((c for c in range(df.shape[1]) if any(ts.text(v) for v in df.iloc[:, c])), None)
    col = [ts.text(v).casefold() for v in df.iloc[:, first] if ts.text(v)] if first is not None else []
    if col and sum(v in {n.casefold() for n in names} for v in col) >= NAME_SHARE * len(col):
        return "contents"
    cells = [ts.text(v) for v in df.values.ravel() if ts.filled(v)]
    return "notes" if cells and median(map(len, cells)) > LONG_TEXT else "data"
