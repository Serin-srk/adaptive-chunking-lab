"""조회 행 고르기 점수 — 질문 낱말마다 무게 = 1 / 그 표에서 그 낱말이 든 행 수(table-search-3 · 2026-12-03).
여러 행에 두루 든 낱말(「crude · oil · NGLs · feedstocks」)이 한 행에만 든 낱말(「Imports」 · 「Total demand」)을 이기지 않게.
「[note 2]」 같은 각주 표시는 세지 않음(질문 「Quarter 2」 의 2 가 각주에 맞던 문항) · 해(19xx · 20xx) 낱말은 1점 그대로.
"""
import re

import table_search as ts

NOTE = re.compile(r"\[[^\]]*\]")


def hits(q: set[str], flat: str, rows: list[str]):
    """행 이름 → 점수 함수(table_dates.pick 에 넘김) — 낱말이 질문에 맞는지는 table_search.score 와 같은 규칙"""
    df: dict[str, int] = {}
    for name in rows:  # 같은 이름 행(여러 부모 밑 「Feedstocks」)도 행마다 셈
        for w in ts.words(NOTE.sub(" ", name)):
            if ts.score(q, flat, w):
                df[w] = df.get(w, 0) + 1
    def score(name: str) -> float:
        own = ts.words(NOTE.sub(" ", name))
        base = sum(1 if ts.YEAR.fullmatch(w) else 1 / df[w] for w in own if w in df)  # 해(2024 · 2025)는 행을 가리키는 열쇠라 안 깎음(분기 줄에도 있어 「Total」 에 짐) · 다른 숫자는 깎음(「… Paz 1」)
        again = sum(w in df for p in NOTE.sub(" ", name).split() for w in ts.words(p)) - sum(w in df for w in own)
        return base + 1e-9 * max(0, again)  # 동점이면 맞은 낱말이 부모 줄 · 자기 줄에 다 든 행이 앞(「Net exports of goods and services Exports Services」 · lookup-row)
    return score


def answer_first(df, s: dict, use: list[int], row: int | None, query: str) -> list[int]:
    """열 순서에서 조건 열(그 행의 값이 질문에 이미 있음 — 「settlement period 34」 · 「APXMIDP」)을 뒤로 — 답 열이 먼저(MID 시험)"""
    if row is None:
        return use
    import table_dates
    qw, qd = ts.words(table_dates.without_dates(query)), table_dates.query_keys(query)
    given = {c for c in use if table_dates.cond(s["columns"][c] or ts.letter(c), df.iat[row, c], qw)
             or any(k.startswith(x) for k in table_dates.dates(ts.text(df.iat[row, c])) for x in qd)}  # 날짜가 맞은 열(settlementDate)도 조건
    return [c for c in use if c not in given] + [c for c in use if c in given]
