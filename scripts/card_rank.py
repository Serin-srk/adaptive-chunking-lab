"""표 카드 순위 다시 매기기(2026-12-03 · 내부 기록 요구 1 · 2)
카드 소개 글의 코사인만으로는 같은 파일 시트끼리 · 이름이 같은 형제 파일끼리 점수 차가 0.01 ~ 0.04 — 표 안에 질문의 낱말 · 날짜가 실제로 있는지를 더함.
- 표 카드끼리만(앞에서 TOP 장) · 표 카드가 차지한 자리는 그대로 → 글 조각 순서 · 섞임은 안 바뀜
- 맞춤 = 질문 낱말 · 날짜 열쇠 중 그 표에 있는 것의 무게 합 / 후보 카드 어딘가에 있는 것의 무게 합(무게 = 후보 카드 중 몇 장에 있나의 역수 log — 흔한 낱말은 덜 셈)
- 표 낱말: 파일 이름 · 시트 이름 · 제목 · 단위 · 열 이름 · 모든 행 이름 / 날짜 열쇠: 해-달 · 해-달-날(날짜 열 · 행 이름 · 열 머리 · 해 · 달 · 날 따로 칸) — 질문은 쓴 세밀도 그대로
- 숫자 낱말은 해(19xx · 20xx)만 · 한 글자 낱말(「년 · 월 · 세」)은 안 셈 — 「settlement period 18」 의 18 · 「월」 이 아무 표에나 맞지 않게
"""
import math
import re
from functools import lru_cache
from pathlib import Path

import table_dates as td
import table_search as ts

TOP, WEIGHT = 30, 0.3  # 개발용 v1 · v2 · v3 로 정함(verification.md) · TOP = 낱말 무게를 세는 앞 카드 수
WIDE = 60  # 다시 매기는 앞 카드 수 — 정답이 코사인 47위여도 끌어올림 · 무게까지 60장으로 세면 먼 카드 몇 장에만 있는 「was · end」 가 무게를 키워 1위가 흔들림(2026-12-04 table-search-rest · 200 은 v10 이 9 → 4)
GRAIN, TITLE = 0.1, 0.1  # 세밀도 맞춤 · 제목 빠짐 — 개발 v2 ~ v10 으로 정함(내부 기록)
YEAR = re.compile(r"(?:19|20)\d{2}")
NOTE = re.compile(r"\[\s*notes?\b[^\]]*\]", re.I)  # 각주 표시만 — 「[Millions of dollars]」 같은 단위 괄호는 둠


def tokens(text: str) -> set[str]:
    return {w for w in ts.words(text) if not ts.SHORT.fullmatch(w) and (YEAR.fullmatch(w) if w.isdigit() else len(w) > 1)}


@lru_cache(maxsize=64)
def sheet(path: str, name: str):
    return ts.sheets_of(path, None if path.lower().endswith(".csv") else name)[name]


@lru_cache(maxsize=512)
def vocab(path: str, name: str, part: int) -> frozenset[str]:
    """그 표의 낱말 + 「@」 붙인 날짜 열쇠(해-달 · 해-달-날)"""
    df = sheet(path, name)
    found = ts.shapes(df)
    if not found:
        return frozenset(tokens(f"{Path(path).stem} {name}"))
    s = found[min(part, len(found) - 1)]
    keep, names = ts.data_rows(df, s), ts.labels(df, s)
    cols = [s["columns"][c] or ts.letter(c) for c in range(df.shape[1])]
    out = tokens(" ".join([Path(path).stem, name, *s["title"], *s["units"], *(c for c in s["columns"] if c)]))
    for n in dict.fromkeys(names):
        out |= tokens(n)
    keys = {k for n in dict.fromkeys(names) for k in td.dates(n)} | {k for c in s["columns"] if c for k in td.dates(c)}
    dcols = td.date_cols(df, s, cols, keep)
    if dcols and keep:
        body = df.iloc[keep, dcols].drop_duplicates()  # 같은 날짜가 시각마다 되풀이 — 서로 다른 줄만
        keys |= {k for row in body.itertuples(index=False) for k, _ in td.row_keys(list(zip([cols[c] for c in dcols], row)))}
    return frozenset(out | {f"@{k[:n]}" for k in keys for n in (7, 10) if len(k) >= n})


def query_tokens(query: str) -> set[str]:
    return tokens(query) | {f"@{k[:10]}" for k in td.query_keys(query)}


def has(word: str, v: frozenset[str]) -> bool:
    """같은 낱말 · 끝 3글자 안쪽만 다른 낱말(조사 · 복수 — 「근로소득은」 ↔ 「근로소득」)"""
    return word in v or (not word.startswith("@") and any(word[:-k] in v for k in (1, 2, 3) if len(word) - k >= 3))


QUARTER = re.compile(r"\bquarter|\bQ[1-4]\b|(?<=\d)Q[1-4]\b|분기|trimestre", re.I)  # 「2020Q2」(분기 시트 열 머리)
BARE_YEAR = re.compile(r"(?:19|20)\d{2}(?:\s*\[[^\]]*\])?\s*")


def grain(text: str, label: bool = False) -> str | None:
    """날짜 세밀도 — 「m」 달 · 「q」 분기 · 「y」 해 · None. 질문은 해가 어디에 있든 「y」, 표 이름 · 열 머리는 해만 있는 칸만 「y」(「1995」 · 「2025 [provisional]」)"""
    if any(len(k) >= 7 for k in td.dates(text)):
        return "m"
    if QUARTER.search(text) and YEAR.search(text):
        return "q"
    return "y" if (BARE_YEAR.fullmatch(text.strip()) if label else YEAR.search(text)) else None


@lru_cache(maxsize=512)
def sheet_grains(path: str, name: str, part: int) -> tuple[str, ...]:
    """시트 표의 행 이름 · 열 머리 날짜 칸마다 세밀도(Annual 「1995」 · Quarter 「Quarter 1 1995」 · 「2020Q2」 · Month 「January 1995」)"""
    df = sheet(path, name)
    found = ts.shapes(df)
    if not found:
        return ()
    s = found[min(part, len(found) - 1)]
    return tuple(g for t in [*ts.labels(df, s), *(c for c in s["columns"] if c)] if (g := grain(str(t), label=True)))


def sheet_grain(path: str, name: str, part: int) -> str | None:
    """가장 많이 쓴 세밀도"""
    seen = sheet_grains(path, name, part)
    return max(set(seen), key=seen.count) if seen else None


@lru_cache(maxsize=512)
def title_words(path: str, name: str, part: int) -> frozenset[str]:
    """표 이름(제목 첫 줄) · 단위의 낱말 — 숫자 · 「[note 1]」 각주 뺌 · 둘째 줄부터(「This worksheet contains …」 안내)는 안 씀(긴 안내 글이 빠짐 몫을 키움)"""
    found = ts.shapes(sheet(path, name))
    s = found[min(part, len(found) - 1)] if found else {"title": [], "units": []}
    words = tokens(NOTE.sub(" ", " ".join([*s["title"][:1], *s["units"]])))
    return frozenset(w for w in (words | tokens(name) if words else words) if not w.isdigit())  # 시트 이름(「England - Qtr」 ↔ 「Quarter」) — 제목 없는 카드는 그대로 다 빠짐(표지)


def identity(keys: list, query: str, q: set[str]) -> list[float]:
    """카드마다 더할 점수 · 0 이하(큰 엑셀 시트 순위 · 2026-12-04 · 시트 107개 통계표 — 코사인 · 낱말 맞춤만으론 명목 ↔ 실질 · 해 ↔ 분기 시트를 못 가름)
    - 세밀도: 질문 세밀도가 시트의 날짜 칸에 있으면 + GRAIN · 시트에 날짜 칸이 있는데 그 세밀도가 없으면 − GRAIN(해 줄 + 분기 줄 섞인 Main Table 은 둘 다 맞음)
    - 제목 빠짐: 제목 낱말 중 후보 절반 이상에 있는 공통 낱말을 빼고 질문에 없는 몫 × TITLE 을 뺌(「Real」 · 「chained」) · 제목이 없는 카드(표지 · 원본 없음)는 다 빠진 것으로"""
    want = grain(query)
    grains = [set(sheet_grains(*k)) if k else set() for k in keys]
    titles = [title_words(*k) if k else frozenset() for k in keys]
    common = {w for w in set().union(*titles) if sum(w in t for t in titles) * 2 >= len(titles)}
    gone = lambda w: not has(w, q) and not any(has(x, frozenset([w])) for x in q)  # noqa: E731 — 낱말 끝이 다른 꼴(percent ↔ percentage)은 양쪽으로
    out = []
    for g, t in zip(grains, titles):
        own = t - common
        miss = 1 if not t else sum(map(gone, own)) / len(own) if own else 0
        out.append((GRAIN * (1 if want in g else -1) if want and g else 0) - TITLE * miss)
    top = {}
    for k, x in zip(keys, out):
        top[k and k[0]] = max(top.get(k and k[0], x), x)
    return [x - top[k and k[0]] for k, x in zip(keys, out)]  # 파일마다 가장 나은 시트가 0 — 같은 파일 시트끼리만 가르고 파일 사이 순서는 그대로(제목 쓰는 법이 다른 ET 5.1 카드가 앞섬)


def pick_side(cards: list, query: str | None):
    """한 파일의 옆 카드(C9) 후보(코사인 순) 중 하나 — 질문의 날짜 세밀도와 같은 시트 > (그 시트들 사이에서만) 질문의 해가 표에 있음 > 시트 이름 낱말이 질문에 더 많이 > 코사인
    (small-xlsx-2 · v7 에서 Annual · Quarter · Month · GWh · Million m3 를 코사인이 못 가름 · 날짜 없는 질문까지 이름 낱말을 쓰면 v6 GHD 「Cable Availability Calcs」 가 「Viking」 을 앞섬)"""
    if not query or len(cards) < 2:
        return cards[0]
    want, q = grain(query), frozenset(tokens(query))
    years = {w for w in q if YEAR.fullmatch(w)}
    if not want:
        return cards[0]

    def key(c):
        d, i, _ = c
        src, sh, part = str(d["meta"]["source"]), d["rows"][i]["loc"]["sheets"][0], d["rows"][i]["loc"].get("table", 0)
        same = Path(src).is_file() and sheet_grain(src, sh, part) == want
        year = same and bool(years & vocab(src, sh, part))  # 분기 표 둘(「Main table - quarterly」 2021 ~ 2026 · 「Quarter」 1995 ~)이 이름 낱말까지 같아 코사인 0.001 차로 요약표 — 2017년 질문(· side-card-year)
        return (-same, -year, -len({w for w in tokens(sh) if has(w, q)}) if same else 0)
    return min(cards, key=key)  # min 은 같으면 앞(코사인 높은) 것


def is_table(d: dict) -> bool:
    """표 길 파일의 카드만 — 작은 엑셀 옆 카드(C9)는 코사인 순서 그대로(행 이름이 많은 시트가 낱말을 다 가져 엉뚱한 시트가 1위 · small-xlsx v6)"""
    return bool((d["meta"].get("expand") or {}).get("table_lookup")) and (d["meta"].get("selection") or {}).get("rule") != "C9"


def rerank(order: list, query: str | None, base) -> list:
    """(문서, 청크 번호, 점수) 순서 — 앞 WIDE 장 표 카드만 「base(카드) + WEIGHT × 맞춤 + identity」 순으로 서로 자리를 바꿈(base = 지금 줄 세우는 점수 · search 의 DEMOTE 포함)"""
    slots = [n for n, (d, _, _) in enumerate(order) if is_table(d)][:WIDE]
    if not query or len(slots) < 2:
        return order
    q = query_tokens(query)
    cards = [order[n] for n in slots]
    keys = [(str(d["meta"]["source"]), d["rows"][i]["loc"]["sheets"][0], d["rows"][i]["loc"].get("table", 0)) if Path(d["meta"]["source"]).is_file() else None
            for d, i, _ in cards]
    seen = [vocab(*k) if k else frozenset() for k in keys]
    df = {w: sum(has(w, v) for v in seen[:TOP]) for w in q}
    weight = {w: math.log(1 + min(len(cards), TOP) / n) for w, n in df.items() if n}
    total = sum(weight.values())
    match = [sum(x for w, x in weight.items() if has(w, v)) / total if total else 0 for v in seen]
    extra = identity(keys, query, q)
    best = sorted(range(len(cards)), key=lambda j: -(base(cards[j]) + WEIGHT * match[j] + extra[j]))  # 안정 정렬 — 점수가 같으면 원래 순서
    out = list(order)
    for n, j in zip(slots, best):
        out[n] = cards[j]
    return out
