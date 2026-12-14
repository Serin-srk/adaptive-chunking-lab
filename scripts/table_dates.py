"""날짜 · 시각 조건 조회(표 검색 2차 · 2026-12-01 · 내부 기록 요구 3 · 4 · 5)
- 질문 · 행 · 열 머리에서 「날짜 열쇠」 해-달 · 해-달-날 · 해-달-날T시[:분] 를 뽑음 — ISO · 31.12.2025 · 15/03/2024(일/월/해 — plan 가정) ·
  21 December 2023 · December 21, 2023 · 21 de diciembre de 2023 · March 2024 · 2019 OCT · 2026년 3월 · 12:00 · hora 15 · 해 · 달 · 날 · 시가 따로 칸(YEAR · MO · DY · HR · hora)
- 시각 「:00」 은 떼고 셈(「12:00」 = 시 12 = hour 칸 12) · 해만 있는 질문은 열쇠 없음(지금처럼 낱말 맞춤)
- 날짜가 맞는 행(열 머리가 날짜면 열)만 남긴 뒤 낱말 + 칸 조건(「APXMIDP」 같은 값 · 「settlement period 34」 처럼 열 이름 + 값) 순
"""
import re

import table_search as ts

YEAR = r"((?:19|20)\d{2})"
MON = "|".join(sorted(ts.MONTHS, key=len, reverse=True))
ISO = re.compile(rf"\b{YEAR}-(\d{{1,2}})-(\d{{1,2}})(?:[T ](\d{{1,2}}):(\d{{2}}))?")
DMY = re.compile(rf"\b(\d{{1,2}})[./](\d{{1,2}})[./]{YEAR}\b")
DAY_MON = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|°)?\s+(?:de\s+)?({MON})\.?,?\s+(?:de\s+|del\s+)?{YEAR}\b", re.I)
MON_DAY = re.compile(rf"\b({MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,\s*{YEAR}\b", re.I)
MON_YEAR = re.compile(rf"\b({MON})\.?,?\s+(?:de\s+|del\s+)?{YEAR}\b", re.I)
YEAR_MON = re.compile(rf"\b{YEAR}\s+({MON})\b", re.I)
KO = re.compile(rf"{YEAR}\s*년\s*(\d{{1,2}})\s*월(?:\s*(\d{{1,2}})\s*일)?")
TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")
HOUR = re.compile(r"\b(?:hora|hour|hr)\s+(\d{1,2})\b", re.I)
PART = {"y": re.compile(r"year|años?|anio", re.I), "m": re.compile(r"mo|month|mes", re.I), "d": re.compile(r"dy|day|d[ií]a", re.I),
        "h": re.compile(r"hr|hour|hora", re.I)}
SAMPLE = 30


def key(y, m, d=None, h=None, mi=None) -> str | None:
    y, m = int(y), int(ts.MONTHS.get(str(m).lower(), m))
    if not 1 <= m <= 12 or (d is not None and not 1 <= int(d) <= 31) or (h is not None and not 0 <= int(h) <= 24):
        return None
    out = f"{y:04d}-{m:02d}" + (f"-{int(d):02d}" if d is not None else "")
    if d is not None and h is not None:
        out += f"T{int(h):02d}" + (f":{int(mi):02d}" if mi and int(mi) else "")
    return out


def dates(t: str) -> list[str]:
    """글 안 날짜(가장 자세한 것부터 · 겹치는 자리는 한 번만)"""
    found, taken = [], []
    pats = ((ISO, lambda g: key(g[0], g[1], g[2], g[3], g[4])), (DMY, lambda g: key(g[2], g[1], g[0])), (DAY_MON, lambda g: key(g[2], g[1], g[0])),
            (MON_DAY, lambda g: key(g[2], g[0], g[1])), (KO, lambda g: key(g[0], g[1], g[2])), (MON_YEAR, lambda g: key(g[1], g[0])), (YEAR_MON, lambda g: key(g[0], g[1])))
    for rx, make in pats:
        for m in rx.finditer(t):
            if not any(a < m.end() and m.start() < b for a, b in taken) and (k := make(m.groups())):
                found.append(k)
                taken.append(m.span())
    return found


def query_keys(q: str) -> set[str]:
    """질문의 날짜 열쇠 — 날이 있는 날짜에 따로 쓴 시각(「12:00 … on 21 December 2023」 · 「hora 15」)을 붙임"""
    times = [(int(h), int(mi)) for h, mi in TIME.findall(q)] + [(int(h), 0) for h in HOUR.findall(q)]
    out = set()
    for k in dates(q):
        if len(k) == 10 and times:
            out |= {key(k[:4], k[5:7], k[8:10], h, mi) for h, mi in times} - {None}
        else:
            out.add(k)
    return out


def row_keys(cells: list[tuple[str, object]]) -> list[tuple[str, str]]:
    """(열쇠, 열 이름) — 칸 안 날짜 + 시 칸(hora · HR) · 해 · 달 · 날이 따로 칸이면 합침"""
    out, parts = [], {}
    for col, v in cells:
        t = ts.text(v)
        part = next((p for p, rx in PART.items() if rx.fullmatch(col.strip())), None)
        if part and re.fullmatch(r"\d{1,4}(?:\.0)?", t):
            parts[part] = (int(float(t)), col)
        elif t:
            out += [(k, col) for k in dates(t)]
    h = parts.get("h")
    out = [(key(k[:4], k[5:7], k[8:10], h[0]) or k, f"{c} · {h[1]}") if h and len(k) == 10 else (k, c) for k, c in out]
    if not out and {"y", "m"} <= parts.keys():
        k = key(parts["y"][0], parts["m"][0], parts.get("d", (None,))[0], (h or (None,))[0])
        out = [(k, " · ".join(parts[p][1] for p in "ymdh" if p in parts))] if k else []
    return out


def without_dates(q: str) -> str:
    for rx in (ISO, DMY, DAY_MON, MON_DAY, KO, MON_YEAR, YEAR_MON, TIME, HOUR):
        q = rx.sub(" ", q)
    return q


def cond(col: str, v, qw: set[str]) -> int:
    """칸 조건 — 글 값이 질문에 통째로 있음(「APXMIDP」 · 「DK1」) · 숫자 값은 열 이름도 질문에 있을 때만(「settlement period 34」)"""
    t = ts.text(v)
    if not ts.filled(t):
        return 0
    if ts.is_num(t):
        name = ts.words(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", col))
        return int(ts.words(t) <= qw and any(w in qw for w in name if not ts.SHORT.fullmatch(w)))
    w = ts.words(t)
    return int(len(t) >= 3 and bool(w) and w <= qw)


def date_cols(df, s: dict, cols: list[str], keep: list[int]) -> list[int]:
    """날짜를 담은 열 — 이름이 해 · 달 · 날 · 시 칸이거나 앞 행 절반 이상에 날짜"""
    sample = keep[:SAMPLE]
    return [c for c in range(df.shape[1]) if any(rx.fullmatch(cols[c].strip()) for rx in PART.values())
            or sum(bool(dates(ts.text(df.iat[r, c]))) for r in sample) * 2 > len(sample)]


def pick(df, s: dict, names: list[str], keep: list[int], query: str, hits, n_rows: int = 3):
    """(행 순서, 날짜가 맞는 열 또는 None, 방법 글, {행: 날짜가 맞은 열 이름들})"""
    rows = [r - s["data"] for r in keep]
    words_order = lambda pool, extra=lambda i: 0: sorted(pool, key=lambda i: (-(hits(names[i]) + extra(i)), i))[:n_rows]  # noqa: E731
    q = query_keys(query)
    if not q:
        return words_order(rows), None, "낱말 맞춤", {}
    cols = [s["columns"][c] or ts.letter(c) for c in range(df.shape[1])]
    found = date_cols(df, s, cols, keep)
    matched = {}
    for i in rows:
        got = {c for k, c in row_keys([(cols[c], df.iat[s["data"] + i, c]) for c in found]) if any(k.startswith(x) for x in q)}
        if got:
            matched[i] = got
    by_head = [c for c in range(s["first_num"], df.shape[1]) if any(k.startswith(x) for k in dates(s["columns"][c]) for x in q)]
    if not matched and not by_head:
        return words_order(rows), None, f"낱말 맞춤(표에 날짜 {', '.join(sorted(q))} 없음)", {}
    qw = ts.words(without_dates(query))  # 날짜 · 시각 숫자(「5 May」 의 5)가 칸 조건(settlement period 5)에 맞지 않게
    extra = lambda i: sum(cond(cols[c], df.iat[s["data"] + i, c], qw) for c in range(df.shape[1]))  # noqa: E731
    return words_order(list(matched) or rows, extra), by_head or None, f"조건 조회(날짜 {', '.join(sorted(q))})", matched
