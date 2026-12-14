"""표 검색 — 판다스 표 길(CSV · 큰 엑셀 · 규칙 C1)을 검색에 잇는다(2026-11-30 사용자 승인 · 내부 기록).

두 단계를 나눔:
1) 의미 검색: 표(시트 안 위아래로 쌓인 표는 따로 · CSV 는 파일)마다 「표 카드」(파일 · 시트 · 제목 줄 · 열 이름 · 단위 · 행 이름) → 청크 줄 · BGE-M3 벡터(batch 가 임베딩)
2) 정형 조회: 카드가 찾히면 pandas 로 그 시트(그 시트만)를 열어 질문 낱말에 맞는 행 · 열의 칸을 셀 주소(시트!B12) · 머리 · 단위와 함께 꺼냄 — 값은 원본 그대로(계산은 frame() 으로)
- 표: 「숫자 행」(숫자 칸 ≥ 2 · 채운 칸의 절반 이상) 사이에 글 칸 2개 이상인 줄(새 머리)이 끼면 새 표 · 숫자 행이 2개 미만인 조각은 다음 표에 붙임
- 머리: 표의 첫 숫자 행(다음 숫자 행이 이어지는 것 — 분류 번호 줄은 건너뜀) 바로 위의 이어진 글 줄(최대 4줄)을 합쳐 열 이름 · 아래 표는 위 표 열 이름을 이어 받음 · 그 위 글 줄은 제목 · 「(단위: …)」 · 「(TWh)」 등은 단위
- 행 이름: 첫 숫자 열 왼쪽 칸들을 합침 · 비면 위 행 값을 이어 받음 · 해가 없는 달 · 분기 이름(「10」 · 「Nov」 · 「3/4」)은 위의 해를 앞에 · 들여 쓴 하위 항목은 위 상위 항목을 앞에
- 숫자 행이 없는 표(날짜 + 값 하나 · 글 목록)는 「느슨한 표」: 머리 = 글 칸 2개 이상인 첫 줄 · 행 이름 = 그 행의 글 칸 전부(2026-12-01 · 카드 0개였던 파일)
- 낱말 맞추기: 달 이름(영 · 서)은 숫자로 · 숫자 앞 0 뗌 · 「2015=100」 같은 기준 해 표기는 뺌
"""
import re
import unicodedata

import pandas as pd

from table_words import ABBR, BASE, CAMEL, GAP, MONTHS, SHORT, WORD, close, score, words  # noqa: F401 — 낱말 맞추기(나눈 파일 · ts.words 로도 부름)

UNIT = re.compile(r"\((?:단위\s*[:：]\s*)?[^()]{0,30}(?:원|명|%|％|천|만|억|백만|£|\$|€|bn|m|millions?|thousands?|index|%p|퍼센트|[tgmk]wh|mtoe|ktoe|tonnes)[^()]{0,20}\)|단위\s*[:：]\s*[^\s,)]+", re.I)
YEAR = re.compile(r"(?:19|20)\d{2}")
INDENT = re.compile(r"\s+|[-·•ㆍ◦∙]\s*|of which", re.I)
PLACE = re.compile(r"[-–—.:x]+|\[[a-z]\]|n/?[ae]", re.I)  # 「N/E」 = 값 없음(banxico · 2026-12-01)
MAX_HEAD, CARD_LABELS, CARD_COLS = 4, 40, 60


def letter(i: int) -> str:
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def is_num(v) -> bool:
    if isinstance(v, (int, float)) and not pd.isna(v):
        return True
    return isinstance(v, str) and bool(re.fullmatch(r"\s*[-−△+]?[0-9][0-9,]*(?:\.[0-9]+)?\s*", v))


def text(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else unicodedata.normalize("NFC", str(v)).strip()


def filled(v) -> bool:
    """값이 있는 칸 — 「-」 · 「..」 · 「[x]」 · 「N/E」 같은 빈칸 표시는 뺌(가계동향 2017년 줄 · ONS · banxico)"""
    return bool(text(v)) and not PLACE.fullmatch(text(v))


def is_data(row) -> bool:
    """숫자 행: 숫자 칸 ≥ 2 · 채운 칸의 절반 이상 — 해만 커지며 늘어선 줄(「2024 · 2025」 머리)은 아님
    shortcut: 값이 우연히 1900~2100 사이로 커지는 줄도 머리로 봄 — 그런 표가 나오면 다음 줄과 견줘 가름"""
    nums = [float(str(v).replace(",", "")) for v in row if is_num(v)]
    years = len(nums) >= 2 and all(n == int(n) and 1900 <= n <= 2100 for n in nums) and all(b > a for a, b in zip(nums, nums[1:]))
    return len(nums) >= 2 and len(nums) * 2 >= sum(map(filled, row)) and not years


def is_key(values: list) -> bool:
    """정수이고 계속 커지는 값(2024 · 2025 · … / 1 · 2 · 3) — 행을 가리키는 열쇠 열"""
    try:
        nums = [float(str(v).replace(",", "")) for v in values]
    except ValueError:
        return False
    return len(nums) >= 2 and all(n == int(n) for n in nums) and all(b > a for a, b in zip(nums, nums[1:]))


def sheets_of(path, sheet: str | None = None) -> dict[str, pd.DataFrame]:
    """시트 이름 → 원본 그대로(머리 없음 · 글자 그대로) · sheet 를 주면 그 시트만 읽음(큰 엑셀 조회가 느렸음 — 2026-12-01)"""
    if str(path).lower().endswith(".csv"):
        import tables
        skip = tables.header_row(path)  # 앞 설명 줄(-BEGIN HEADER- 등)은 건너뛰고 · 그 줄 수만큼 빈 줄을 채워 주소 = 원본 줄 번호
        df = pd.read_csv(path, header=None, skiprows=skip, dtype=object, low_memory=False, encoding_errors="replace")
        return {"(CSV)": pd.concat([pd.DataFrame([[None] * df.shape[1]] * skip, columns=df.columns), df], ignore_index=True) if skip else df}
    if sheet is not None:
        return {sheet: pd.read_excel(path, sheet_name=sheet, header=None, dtype=object)}
    return pd.read_excel(path, sheet_name=None, header=None, dtype=object)


def parts(rows: list) -> list[tuple[int, int]]:
    """위아래로 쌓인 표마다 (시작 줄, 끝 줄) — 숫자 행 사이에 칸 2개 이상 채운 숫자 아닌 줄(새 머리)이 끼면 새 표 · 숫자 행 2개 미만 조각은 다음 표에 붙임"""
    data = [r for r, row in enumerate(rows) if is_data(row)]
    out, lo, count = [], 0, 0
    for a, b in zip(data, data[1:] + [None]):
        count += 1
        head = b is not None and any(sum(map(filled, rows[r])) >= 2 and not any(text(v) and not filled(v) for v in rows[r]) for r in range(a + 1, b))  # 값이 빈칸 표시(「.....」)인 줄은 값 없는 행 — 새 머리 아님(통계표 14 · 15행 · lookup-row)
        if head and count >= 2:
            out.append((lo, a + 1))
            lo, count = a + 1, 0
    return out + [(lo, len(rows))]


def shape(df: pd.DataFrame, lo: int = 0, hi: int | None = None) -> dict | None:
    """줄 lo ~ hi 안의 표 하나: 머리 · 제목 · 단위 · 첫 숫자 열 · 행 이름 — 숫자 행이 없으면 None(표가 아닌 시트 · 목차)"""
    rows, hi = df.values.tolist(), len(df) if hi is None else hi
    cand = [r for r in range(lo, hi) if is_data(rows[r])]
    nxt = {a: b for a, b in zip(cand, cand[1:])}
    data = next((r for r in cand if r not in nxt or not any(text(v) for k in range(r + 1, nxt[r]) for v in rows[k])), None)  # 다음 숫자 행이 바로 이어지는 첫 행
    if data is None:
        return None
    top = data - 1
    while top >= lo and data - top <= 6 and not any(text(v) for v in rows[top]):  # 머리와 데이터 사이 빈 줄은 건너뜀
        top -= 1
    head = []
    for r in range(top, max(lo - 1, top - MAX_HEAD), -1):
        cells = [text(v) for v in rows[r] if text(v)]
        if not cells or all(UNIT.fullmatch(c) for c in cells):  # 빈 줄 · 단위만 있는 줄 위는 제목
            break
        head.insert(0, r)
    while len(head) > 1 and sum(map(filled, rows[head[0]])) == 1:  # 머리 바로 위에 붙은 한 칸짜리 줄은 제목(「Electricity generated … (TWh)」)
        head.pop(0)
    sample = rows[data:min(hi, data + 30)]
    numeric = [c for c in range(df.shape[1]) if (vals := [row[c] for row in sample if filled(row[c])]) and sum(map(is_num, vals)) * 2 >= len(vals)]
    if not numeric:
        return None
    if len(numeric) > 1 and is_key([row[numeric[0]] for row in sample if text(row[numeric[0]])]):
        numeric = numeric[1:]  # 맨 왼쪽 숫자 열이 열쇠(연도 · 시각 · 번호)면 행 이름 열 — shortcut: 늘어나는 정수 값 열이 맨 왼쪽이면 잘못 볼 수 있음
    words_cols = [c for c in range(df.shape[1]) if c not in numeric and any(filled(row[c]) for row in sample)]
    last_text = max((c for c in words_cols if c < sorted(numeric)[len(numeric) // 2]), default=-1)  # 항목 번호 · 이름 열 오른쪽부터 값
    named = [c for c in numeric if c > last_text and any(text(rows[r][c]) for r in head) and not UNIT.fullmatch(" ".join(text(rows[r][c]) for r in head))]
    first_num = named[0] if named else next((c for c in numeric if c > last_text), numeric[0])  # 머리가 빈 왼쪽 숫자 열(연도 · 월)은 행 이름 열
    used = {c for row in sample for c, v in enumerate(row) if text(v)}
    cols = [n if c in used else "" for c, n in enumerate(header_names(rows, head, first_num, df.shape[1]))]  # 데이터가 없는 열(가로로 이어 받은 머리만)은 뺌
    above = [text(v) for r in range(lo, head[0] if head else data) for v in rows[r] if text(v)]
    units = sorted({m.group(0) for s in above + [text(rows[r][c]) for r in head for c in range(df.shape[1])] for m in UNIT.finditer(s)})
    return {"data": data, "end": hi, "head": head, "first_num": first_num, "columns": cols, "title": [t for t in above if not UNIT.fullmatch(t)][:6], "units": units}


def header_names(rows: list, head: list[int], first_num: int, width: int) -> list[str]:
    """열마다 머리 줄들을 위아래로 합친 이름 — 값 열은 가로로 합쳐진 머리(왼쪽 값)를 이어 받음"""
    cols = []
    for c in range(width):
        parts_, last = [], ""
        for r in head:
            v = text(rows[r][c]) or next((text(rows[r][k]) for k in range(c - 1, first_num - 1, -1) if text(rows[r][k])), "") if c >= first_num else text(rows[r][c])
            if v and v != last:
                parts_.append(v)
                last = v
        cols.append(" ".join(parts_))
    return cols


def loose(df: pd.DataFrame) -> dict | None:
    """숫자 행이 없는 표(날짜 + 값 하나 · 글 목록) — 머리 = 글 칸 2개 이상인 첫 줄 · 모든 열이 값 열 · 행 이름은 그 행의 글 칸 전부"""
    rows = df.values.tolist()
    head = next((r for r, row in enumerate(rows) if sum(bool(text(v)) and not is_num(v) for v in row) >= 2), None)
    if head is None or head + 1 >= len(rows):
        return None
    above = [text(v) for r in range(head) for v in rows[r] if text(v)]
    return {"data": head + 1, "end": len(rows), "head": [head], "first_num": 0, "columns": [text(v) for v in rows[head]], "loose": True,
            "title": [t for t in above if not UNIT.fullmatch(t)][:6], "units": sorted({m.group(0) for s in above + [text(v) for v in rows[head]] for m in UNIT.finditer(s)})}


def shapes(df: pd.DataFrame) -> list[dict]:
    """시트 안 표들(위에서 아래로) — 아래 표의 열 이름은 위 표 이름을 앞에 이어 받음(「1분위」 아래 「금액」)"""
    out = []
    for lo, hi in parts(df.values.tolist()):
        s = shape(df, lo, hi)
        if s and out:
            prev = out[-1]["columns"]
            s["columns"] = [(f"{p} {n}" if p and p not in n else n or p) if n else "" for p, n in zip(prev + [""] * len(s["columns"]), s["columns"])]
        if s:
            out.append(s)
    return out or [s for s in [loose(df)] if s]


def depth(v) -> int:
    """들여쓰기 깊이 — 앞 빈칸 수 · 앞 기호(「-」 · 「·」)나 「of which」면 더 깊게"""
    raw = unicodedata.normalize("NFC", str(v))
    rest = raw.lstrip()
    return len(raw) - len(rest) + (4 if INDENT.match(rest) else 0)


def month_like(name: str) -> bool:
    return len(name) <= 12 and all(re.fullmatch(r"[0-9/.\-]+|q[1-4]|h[12]", w) or w in MONTHS for w in name.lower().replace(".", " ").split())


def labels(df: pd.DataFrame, s: dict) -> list[str]:
    """데이터 행마다 행 이름(첫 숫자 열 왼쪽 · 빈 칸은 위 값 이어 받음 · 해 없는 달 · 분기는 위의 해를 앞에 · 들여 쓴 하위 항목은 상위 항목을 앞에)"""
    rows = df.values.tolist()[s["data"]:s["end"]]
    if s.get("loose") or not s["first_num"]:  # 행 이름 열이 없으면(첫 열이 숫자 · REG 「NOMBREREG」 이 뒤에) 그 행의 글 칸
        return [" ".join(text(v) for v in row if text(v) and not is_num(v)) for row in rows]
    carry, stack, out, year = [""] * s["first_num"], [[] for _ in range(s["first_num"])], [], ""
    for row in rows:
        for c in range(s["first_num"]):
            if t := text(row[c]):
                if re.search(r"[^\W\d_]", t):  # 위 단계(더 얕게 들여 쓴 줄)를 모두 앞에 — 같은 깊이 형제는 아님(ONS 「 01 Food」 · banxico ● ⚬ ￭ 세 단)
                    while stack[c] and stack[c][-1][0] >= depth(row[c]):
                        stack[c].pop()
                    stack[c].append((depth(row[c]), t))
                    t = " ".join(x for _, x in stack[c])
                carry[c] = t
                carry[c + 1:] = [""] * (s["first_num"] - c - 1)
        name = " ".join(v for v in carry if v)
        if m := YEAR.search(name):
            year = m.group(0)
        elif year and name and month_like(name):
            name = f"{year} {name}"
        out.append(name)
    return out


def data_rows(df: pd.DataFrame, s: dict) -> list[int]:
    """값이 있는 데이터 행 번호(0부터) — 표 밑 각주 · 빈 줄은 뺌(느슨한 표는 무엇이든 채운 행)"""
    ok = (lambda row: any(text(v) for v in row)) if s.get("loose") else (lambda row: any(is_num(v) for v in row[s["first_num"]:]))  # noqa: E731
    return [s["data"] + i for i, row in enumerate(df.values.tolist()[s["data"]:s["end"]]) if ok(row)]


def catalog(path) -> list[dict]:
    """표마다 정보 — 시트 · 표 번호 · 시트 유형(sheet_kind) · 머리 줄 · 열(이름 · 엑셀 열 글자) · 단위 · 제목 · 칸 범위 · 행 이름(앞 CARD_LABELS 개)"""
    import sheet_kind
    out, frames, hide = [], sheets_of(path), sheet_kind.hidden(path)
    for name, df in frames.items():
        found = shapes(df)
        kind = sheet_kind.kind(name, df, found, set(frames), hide)
        if not found:
            out.append({"sheet": name, "table": False, "rows": len(df), "sheet_type": kind})
        for i, s in enumerate(found):
            keep, names = data_rows(df, s), labels(df, s)
            first, last = s["data"] + 1, (keep[-1] + 1 if keep else s["end"])
            out.append({"sheet": name, "part": i, "table": True, "sheet_type": kind, "header_rows": [r + 1 for r in s["head"]], "data_rows": [first, last],
                        "range": f"{name}!A{first}:{letter(df.shape[1] - 1)}{last}", "title": s["title"], "units": s["units"],
                        "columns": [{"letter": letter(c), "name": n} for c, n in enumerate(s["columns"]) if n and c >= s["first_num"]],
                        "label_columns": [letter(c) for c in range(s["first_num"])],
                        "labels": list(dict.fromkeys(names[r - s["data"]][:80] for r in keep if names[r - s["data"]]))[:CARD_LABELS]})
    return out


def card_text(file: str, t: dict) -> str:
    cols = [c["name"] for c in t["columns"]]
    more = f" … 외 {len(cols) - CARD_COLS}열" if len(cols) > CARD_COLS else ""  # 카드가 예산(2,000토큰)을 넘어 통째로 빠지지 않게
    part = f" (표 {t['part'] + 1})" if t.get("part") else ""
    return (f"{file} · {t['sheet']}{part} · {' '.join(t['title'])}\n단위: {', '.join(t['units']) or '없음'}\n열: {' · '.join(cols[:CARD_COLS])}{more}\n"
            f"행: {' · '.join(t['labels'])}")


def lookup(path, sheet: str, query: str, part: int = 0, n_rows: int = 3, n_cols: int = 6) -> dict:
    """질문 낱말이 행 이름에 가장 많이 맞는 행 n_rows · 열 이름에 잘 맞는 열 순(없으면 앞 열들)의 칸 — 셀 주소 · 머리 · 단위와"""
    df = sheets_of(path, None if str(path).lower().endswith(".csv") else sheet)[sheet]
    found = shapes(df)
    if not found:
        return {"sheet": sheet, "cells": [], "text": ""}
    s = found[unit_part(found, min(part, len(found) - 1), query)]
    q, names, keep = words(query), labels(df, s), data_rows(df, s)
    flat = unicodedata.normalize("NFC", query.lower())
    hits = lambda name: score(q, flat, name)  # noqa: E731
    import row_rank, table_dates
    order, by_head, how, matched = table_dates.pick(df, s, names, keep, query, row_rank.hits(q, flat, [names[r - s["data"]] for r in keep]), n_rows)  # 날짜가 있으면 조건 조회 · 없으면 낱말 순
    cols = by_head or [c for c in range(s["first_num"], df.shape[1]) if s["columns"][c]]
    best = max((hits(s["columns"][c]) for c in cols), default=0)
    hit = sorted((c for c in cols if best and hits(s["columns"][c]) >= max(1, best - 1)), key=lambda c: -hits(s["columns"][c]))  # 가장 잘 맞는 열부터 − 1 까지
    use = row_rank.answer_first(df, s, (hit or cols)[:n_cols], s["data"] + order[0] if order else None, query)
    cells, lines = [], []
    for i in order:
        r = s["data"] + i
        got = [(c, text(df.iat[r, c])) for c in use if text(df.iat[r, c])]
        cells += [{"cell": f"{sheet}!{letter(c)}{r + 1}", "row": names[i], "column": s["columns"][c], "value": v} for c, v in got]
        lines.append(f"- {names[i]}" + (f" [날짜 맞음: {' / '.join(sorted(matched[i]))}]" if i in matched else "") + ": " + " · ".join(f"{s['columns'][c]} = {v} ({letter(c)}{r + 1})" for c, v in got))
    unit = f" · 단위 {', '.join(s['units'])}" if s["units"] else ""
    return {"sheet": sheet, "cells": cells, "text": f"[{sheet}{unit} · {how}]\n" + "\n".join(lines)}


def unit_part(found: list[dict], part: int, query: str) -> int:
    """질문의 단위 낱말(GWh)이 카드 표 단위엔 없고 같은 시트 다른 표 하나에만 있으면 그 표(설비 MW 표 카드 · 정답은 발전량 GWh 표 · lookup-row)"""
    q = words(query)
    has = [i for i, s in enumerate(found) if any(w in q for u in s["units"] for w in words(u) if len(w) >= 2 and not w.isdigit())]
    return has[0] if len(has) == 1 and part not in has else part


def frame(path, sheet: str, part: int = 0) -> pd.DataFrame:
    """계산용 — 열 이름을 붙인 데이터 행(인덱스 = 엑셀 행 번호 · 값은 원본 그대로 · 숫자는 pd.to_numeric 으로)"""
    df = sheets_of(path, None if str(path).lower().endswith(".csv") else sheet)[sheet]
    s = shapes(df)[part]
    body = df.iloc[s["data"]:s["end"]].copy()
    body.columns = [n or letter(c) for c, n in enumerate(s["columns"])]
    body.index = range(s["data"] + 1, s["data"] + 1 + len(body))
    body.insert(0, "행 이름", labels(df, s))
    return body
