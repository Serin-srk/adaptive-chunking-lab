"""표 목록 결과(정형 CSV · 큰 엑셀 — 장부 C1)를 결과 화면 run.json 으로(내부 기록).

export_result.export 가 meta 의 method 가 table 일 때 부름. 표 카드(실제 검색 단위)를 청크 자리에 · 표마다 원본 칸 미리보기 ·
표가 없는 시트는 「청크 밖」. 계산은 여기서만 — 화면(viewer/result.js)은 그리기만. 원본은 읽기만.
"""
import json
from pathlib import Path

import rules as ledger
import result_search
import table_search
import tables
from metrics import stats

ROOT = Path(__file__).resolve().parent.parent
ROWS, COLS = 12, 12  # 미리보기 — 앞 데이터 줄 · 열 수(가정 · plan.md)
SHEET_KO = {"data": "데이터", "contents": "목차", "notes": "안내 · 설명", "hidden": "숨긴 시트"}
RETRIEVER = ["질문을 표 카드와 같은 임베딩 모델로 벡터로 바꿈", "표 카드(시트 · 열 이름 · 단위 · 행 이름) 중 가까운 것을 찾음",
             "찾은 카드의 표를 판다스로 열어 질문 낱말에 맞는 행 · 열 칸을 셀 주소 · 머리 · 단위와 함께 넘김(table_search.lookup)"]


def preview(df, t: dict) -> dict:
    """머리 줄 + 앞 데이터 ROWS 줄 · 앞 COLS 열 — 줄 번호는 엑셀(CSV 는 원본) 줄 번호 그대로"""
    first, last = t["data_rows"]
    cols = range(min(df.shape[1], COLS))
    line = lambda r: {"no": r + 1, "cells": [table_search.text(df.iat[r, c]) for c in cols] if r < len(df) else []}  # noqa: E731
    body = range(first - 1, min(last, first - 1 + ROWS))
    return {"cols": [table_search.letter(c) for c in cols], "head": [line(r - 1) for r in t["header_rows"]], "rows": [line(r) for r in body],
            "more_rows": max(0, last - first + 1 - len(body)), "more_cols": max(0, df.shape[1] - len(cols))}


def card_chunk(i: int, c: dict, loc_lines) -> dict:
    """표 카드 한 줄 → 화면 청크(export_result.chunks 와 같은 칸)"""
    loc = c.get("loc") or {}
    part = f" · 표 {loc['table'] + 1}" if loc.get("table") else ""
    return {"i": i, "text": c["embed"], "context": c["embed"], "send": c.get("send"), "tokens": c.get("tokens", 0),
            "headings": [f"{(loc.get('sheets') or ['—'])[0]}{part}"], "labels": c.get("labels", []), "refs": [], "boxes": [],
            "kind": "table", "kind_ko": "표", "rule": "C1", "rule_status": ledger.BY_ID["C1"]["status"],
            "unit": None, "unit_size": None, "piece_size": None, "loc": loc_lines(loc), "flags": []}


def flow(meta: dict, path: Path, catalog: list[dict], rows: list[dict], model: str = "") -> list[dict]:
    """처리 단계 — 읽기 → 표 판정 → 표 찾기 → 검색 준비(본 것 → 고른 것)"""
    sel, csv = meta.get("selection") or {}, path.suffix.lower() == ".csv"
    sheets = list(dict.fromkeys(t["sheet"] for t in catalog))
    kinds = {}
    for t in catalog:
        kinds[SHEET_KO.get(t["sheet_type"], t["sheet_type"])] = kinds.get(SHEET_KO.get(t["sheet_type"], t["sheet_type"]), 0) + 1
    tok = [c["tokens"] for c in rows]
    return [
        {"title": "읽기", "saw": f"{path.suffix.lstrip('.').upper()} · {'CSV 한 장' if csv else f'시트 {len(sheets)}개'}",
         "chose": "판다스로 원본 칸 그대로(Docling · OCR 안 씀)", "why": "AI: 안 씀(무료)"},
        {"title": "표 판정", "saw": f"글 칸(4낱말 이상) {tables.TEXT_SHARE:.0%} 미만인 CSV" if csv else f"채운 칸 {tables.BIG:,}개 이상인 엑셀",
         "chose": "표 목록 — 자르지 않음", "rule": sel.get("rule"), "status": (ledger.BY_ID.get(sel.get("rule")) or {}).get("status"), "why": sel.get("why")},
        {"title": "표 찾기", "saw": " · ".join(f"{k} {n}" for k, n in kinds.items()), "chose": f"표 {len(rows)}개 — 표마다 카드 하나",
         "why": "시트 안에 표가 여럿이면 따로 · 표가 없는 시트는 카드 없음(「청크 밖 요소」 탭)"},
        {"title": "검색 준비", "saw": f"표 카드 {len(rows)}개 · 평균 {round(sum(tok) / len(tok)) if tok else 0} · 최대 {max(tok, default=0)} 토큰",
         "chose": f"임베딩 {model}", "why": (meta.get("expand") or {}).get("how")},
    ]


def export(folder: Path, stem: str, meta: dict, out_root: Path) -> Path:
    import export_result as er  # loc_lines · steps 를 같이 씀(export_result 가 이 파일을 부름 — 위에서 부르면 서로 물림)
    info = json.loads((folder / meta.get("table_json", f"{stem}.table.json")).read_text(encoding="utf-8"))
    path = (ROOT / meta["source"]).resolve()
    source = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else meta["source"]  # index 의 폴더 묶음이 절대 경로로 깨지지 않게
    rows = [card_chunk(i, c, er.loc_lines) for i, c in enumerate(er.read_lines(folder / f"{stem}.chunks.jsonl"))]
    catalog = info["catalog"]
    frames = table_search.sheets_of(path)  # 미리보기용 — 시트마다 한 번만 읽음
    grids = [preview(frames[t["sheet"]], t) for t in catalog if t["table"]]
    plain = [{"ref": f"sheet:{t['sheet']}", "label": "시트", "layer": SHEET_KO.get(t["sheet_type"], t["sheet_type"]), "heading": False, "boxes": [],
              "text": f"{t['sheet']} — 표 없음 · {t.get('rows', 0)}줄"} for t in catalog if not t["table"]]
    size = max((c["tokens"] for c in rows), default=0) or 512
    sel = meta.get("selection") or {}
    cards = {"format": path.suffix.lstrip("."), "pages": 0, "tokens": None, "language": None, "layout": None, "method": meta.get("method"),
             "method_label": "표 목록", "rule": sel.get("rule"), "why": sel.get("why"), "fallback": False, "chain": [], "chunks": len(rows),
             "kinds": {"표": len(rows)} if rows else {}, "quality": {}, "ai": [], "usd": 0, "rechunk": {},
             "sheets": len(dict.fromkeys(t["sheet"] for t in catalog)), "plain_sheets": len(plain)}
    method = {"label": "표 목록", "source": "파이프라인", "name": meta.get("method"), "desc": sel.get("why", ""), "params": {}, "size": size}
    result = {"meta": {"name": stem, "source": source, "created": meta.get("created"), "docling": None, "tokenizer": "BAAI/bge-m3",
                       "max_tokens": size, "profile": {"형식": path.suffix.lstrip(".")}},
              "pages": [], "elements": [], "result": {
                  "cards": cards, "flow": flow(meta, path, catalog, rows, result_search.model_of(folder / f"{stem}.meta.json")), "steps": er.steps(meta | {"method_label": "표 목록", "plan": (plan := meta.get("plan") or {}) | {"mode": (plan.get("mode") or {}) | {"source": "장부 C1"}}}), "rules": [], "tables": grids,
                  "search": {"retriever": RETRIEVER, "widen": (meta.get("expand") or {}).get("how"), "model": result_search.model_of(folder / f"{stem}.meta.json"), "exam": None},
                  "quality": [], "read_check": [], "changes": [], "folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder)},
              "strategies": {"result": {"method": method, "chunks": rows, "uncovered": plain, "stats": stats([c["tokens"] for c in rows], size)}}}
    out = er.place(out_root, stem, source)
    (out / "run.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return out
