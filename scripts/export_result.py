"""파이프라인 · batch 결과 폴더를 「결과」 화면용 파일로 바꾼다 — 계산은 여기서만, 화면(viewer/result.js)은 그리기만.

실행: uv run python scripts/export_result.py <결과 폴더> [<결과 폴더> …]
읽음: <폴더>/<이름>.meta.json · chunks.jsonl · blocks.jsonl · quality.json · changes.jsonl · docling.json(원본 위치)
씀:   experiments/results/<이름>/run.json + pages/<쪽>.png(PDF · 그림 파일만) · experiments/results/index.json
모양은 실험 화면의 run.json 과 같게(방식 하나 = 실제로 쓴 방식) — 그리기 코드를 같이 쓴다. 원본은 읽기만.
"""

import json
import sys
from pathlib import Path

from docling_core.types.doc import DoclingDocument

import current
import export_table
import ai_breaker
from export_files import IMAGE_SUFFIXES, PAGE_PX, pages, place, read_lines  # noqa: F401 — 쪽 그림 · 화면 폴더(나눈 파일 · 다시 내보냄)
import messages
import result_search
import rules as ledger
import source_map
import strategies as strat
from metrics import stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "experiments" / "results"
KINDS = {"text": "본문", "heading": "제목", "table": "표", "clause": "조항", "figure": "그림",
         "formula": "수식", "list": "목록", "mixed": "복합"}
LANGS = {"iso:ko": "한국어", "iso:en": "영어", "iso:es": "스페인어", "iso:ja": "일본어", "iso:zh": "중국어", "iso:fr": "프랑스어", "iso:de": "독일어"}
LAYOUTS = {"prose": "줄글", "clause": "조항식", "table": "표 위주", "slides": "슬라이드", "default": "분류 안 함"}
SEVERITY = {"실패": 0, "경고": 1, "확인 불가": 2, "통과": 3, "값": 4, "해당 없음": 5}
LISTS = {"lost": "빠짐", "lost_where": "빠진 자리", "lost_numbers": "빠진 숫자", "split": "칸이 갈림", "astray": "다른 칸에 섞임",
         "over": "넘침", "unknown": "모름", "reasons": "이유"}  # 품질 점검 칸 → 화면 말


def chunk_flags(c: dict, located: bool) -> list[str]:
    size = c.get("piece_size")
    return [f for f, on in (("AI 가 고친 글", c.get("ai_edited")), ("복구한 글", c.get("repaired")),
                            ("원본 위치 없음", not located), ("크기 넘음", size and c.get("tokens", 0) > size + 64)) if on]


def span(v) -> str:
    return f"{v[0]}–{v[1]}" if isinstance(v, list) and len(v) == 2 and v[0] != v[1] else str(v[0] if isinstance(v, list) and v else v)


def loc_lines(loc: dict | None) -> list[str]:
    """원본 위치(locations.py 의 loc)를 사람이 읽는 줄로 — 형식마다 칸이 다름 · 좌표 칸은 쪽 번호만"""
    loc, out = loc or {}, []
    names = {"slides": "슬라이드", "sheets": "시트", "cells": "칸", "tables": "표 번호", "source_tables": "원본 표 번호",
             "sheet_type": "시트 유형", "header_rows": "머리 줄", "columns": "열", "units": "단위"}
    for k, v in loc.items():
        if not v or k in ("paths", "objects"):
            continue
        if k in ("heading_path", "source_heading_path"):
            out.append(("원본 " if k.startswith("source") else "") + "제목 경로: " + " › ".join(v))
        elif k in ("paragraphs", "source_paragraphs", "lines"):
            out.append(f"{'원본 ' if k.startswith('source') else ''}{'줄' if k == 'lines' else '문단'} {span(v)}")
        elif k == "boxes":
            out.append("쪽 " + ", ".join(str(n) for n in dict.fromkeys(b[0] for b in v)))
        elif k == "figures":
            out.append("그림: " + ", ".join(f"{f.get('type')}({f.get('confidence')})" for f in v))
        else:
            out.append(f"{names.get(k, k)} " + (", ".join(map(str, v)) if isinstance(v, list) else str(v)))
    return out


def chunks(rows: list[dict], doc, status: dict) -> list[dict]:
    """청크 줄 → 화면 청크(실험 화면 칸 + 결과 칸). 종류가 없는 방식(고정 256 등)은 본문"""
    items = {it.self_ref: it for it in source_map.doc_items(doc)} if doc else {}
    out = []
    for i, c in enumerate(rows):
        found = [items[r] for r in c.get("refs", []) if r in items]
        kind = c.get("content_kind") or (c.get("kind") if c.get("kind") in KINDS else "text")
        box = [b for it in found for b in source_map.boxes(it, doc)]
        out.append({"i": i, "text": c["embed"], "context": c["embed"], "send": c.get("send"), "tokens": c.get("tokens", 0),
                    "headings": c.get("headings", []), "labels": c.get("labels", []), "refs": [it.self_ref for it in found],
                    "boxes": box, "kind": kind, "kind_ko": KINDS[kind], "rule": c.get("rule"), "rule_status": status.get(c.get("rule")),
                    "unit": c.get("unit"), "unit_size": c.get("unit_size"), "piece_size": c.get("piece_size"),
                    "loc": loc_lines(c.get("loc")), "flags": chunk_flags(c, bool(found) or not doc)})
    return out


WORDS = {"how": "방식", "pictures": "그림", "types": "종류", "low_confidence": "확신 낮음", "file": "파일", "by": "판정",
         "basis": "근거", "layer_recall": "글자층 대조", "chunking": "청킹", "fixed": "고침", "found": "찾음", "note": "참고",
         "문자 몫": "문자 비율", "까닭": "이유", "스캔 쪽": "스캔 페이지"}  # 기록 안 한국어 칸 이름 → 화면 말(기록은 그대로)


def brief(v) -> str:
    """meta 값을 한 줄로 — 사전은 값이 있는 칸만(0 · 빈 것은 뺌 · 160자까지), 목록은 개수 · 아는 영어 칸 이름은 한국어로"""
    if isinstance(v, dict):
        return " · ".join(f"{WORDS.get(k, k)} {brief(x)}" for k, x in v.items() if x not in (0, None, "", [], {}, False))[:160] or "고친 것 없음"
    if isinstance(v, list):
        return ", ".join(map(str, v)) if len(v) <= 3 and all(not isinstance(x, (dict, list)) for x in v) else f"{len(v)}개"
    return "—" if v is None else str(v)


PLAIN = {"adaptive@v1": "적응형 — 본문 · 표 · 조항처럼 내용 종류마다 다른 규칙", "layered@128": "두 층 — 구조 단위 + 검색 조각"}  # 화면에 쓰는 쉬운 이름(2026-12-11)
NAME_KO = {"Fallback": "대체 방식", "임베딩 잘림": "검색용 글 잘림"}  # 품질 점검 항목 이름 — 원본 quality.json 이름은 그대로
label = lambda meta: PLAIN.get(meta.get("method")) or meta.get("method_label") or meta.get("method")


# 2026-12-14 이름을 바꾼 화면 말 — 그 전에 만든 결과(meta · quality.json 에 옛 이름)도 새 이름으로 보이게(영어 사전은 새 이름만 앎)
RENAMED = {"스캔 쪽 AI 읽기": "스캔 페이지 AI 읽기", "웹 페이지 틀 걸러내기": "웹 페이지 메뉴 · 머리글 걸러내기",
           "그림 설명 · 세우기": "그림 설명 · 바로 세우기", "짝 PDF 쪽 빌림": "짝 PDF 에서 쪽 번호 빌려 오기",
           "글자층 없는 쪽은 대조 못 함(확인 불가 몫)": "글자층 없는 쪽은 대조하지 못함(확인 불가로 셈)"}


def steps(meta: dict) -> list[dict]:
    """처리 과정 — 파싱 단계마다 했나 · 왜 · 결과 한 줄 → 고른 방식 → 대체"""
    plan = meta.get("plan") or {}
    rows = [{"step": RENAMED.get(p["step"], p["step"]), "did": p.get("applies", True), "rule": p.get("rule"), "status": p.get("status"),
             "what": p.get("why") if p.get("applies") is False else brief(meta.get(p.get("meta")))} for p in plan.get("parsing", [])]
    mode = plan.get("mode") or {}
    sel = meta.get("selection") or {}
    rows.append({"step": "청킹 방식 고르기", "did": True, "rule": sel.get("rule"), "status": None,
                 "what": f"{label(meta)} — {sel.get('why') or mode.get('why') or ''} ({mode.get('source', '')})"})
    for f in plan.get("fallback", []):
        rows.append({"step": "대체", "did": True, "rule": f.get("rule"), "status": None, "what": brief(f)})
    return rows


def note_text(x) -> str:
    """목록 칸 하나 — 사전({where, head, …})이면 「자리 — 앞 글」, 아니면 그대로"""
    if isinstance(x, dict):
        return " — ".join(str(x[k]) for k in ("where", "head") if x.get(k)) or str(x)
    return str(x)


def quality_rows(q: dict) -> list[dict]:
    """품질 점검 10항목 — 상태 + 문제 예(목록 칸마다 앞 3개) + 설명"""
    rows = []
    for name, v in (q.get("items") or {}).items():
        notes = [f"{ko}: {note_text(x)}" for k, ko in LISTS.items() for x in (v.get(k) or [])[:3] if isinstance(v.get(k), list)]
        notes += [RENAMED.get(str(v[k]), str(v[k])) for k in ("why", "note") if v.get(k)]
        rows.append({"name": NAME_KO.get(name, name), "status": v.get("status", "—"), "notes": notes})
    return sorted(rows, key=lambda r: SEVERITY.get(r["status"], len(SEVERITY)))  # 문제 있는 항목부터 · 같은 상태는 원래 순서


def rules(meta: dict) -> list[dict]:
    """이 문서에서 쓴 내용 종류별 규칙 — 종류 · 크기 · 규칙 설명 · 장부 상태"""
    plan, content = meta.get("plan") or {}, meta.get("content") or {}
    what = {r["rule"]: r for r in plan.get("content_rules", [])}
    used = content.get("rows") or {}
    return [{"kind": KINDS.get(k, k), "count": (content.get("blocks") or {}).get(k, 0), "unit": r.get("unit"),
             "piece": r.get("piece"), "rule": r.get("rule"), "what": what.get(r.get("rule"), {}).get("what"),
             "status": what.get(r.get("rule"), {}).get("status")} for k, r in used.items()]


def cards(meta: dict, rows: list[dict], q: dict, pages_: list[dict]) -> dict:
    """맨 위 요약 — 문서 · 방식 · 내용 종류 · 품질 · AI"""
    prof, sel = meta.get("profile") or {}, meta.get("selection") or {}
    usage = meta.get("ai_usage") or {}
    status = [r["status"] for r in quality_rows(q)]
    kinds, missed = {}, ai_breaker.without_ai(usage)
    for c in rows:
        kinds[c["kind_ko"]] = kinds.get(c["kind_ko"], 0) + 1
    return {"format": (prof.get("file") or {}).get("actual") or Path(meta["source"]).suffix.lstrip("."),
            "pages": len(pages_), "tokens": (prof.get("size") or {}).get("tokens"),
            "language": LANGS.get(lang := (prof.get("language") or {}).get("main"), lang),
            "layout": LAYOUTS.get(lay := (prof.get("kind") or {}).get("layout"), lay),
            "method": meta.get("method"), "method_label": label(meta), "rule": sel.get("rule"),
            "why": sel.get("why"), "fallback": sel.get("fallback"), "chain": [f"{c['from']} → {c['to']} ({c['why']})" for c in sel.get("chain") or []],
            "chunks": len(rows), "kinds": kinds,
            "quality": {s: status.count(s) for s in ("통과", "경고", "실패", "확인 불가")},
            "ai": [{"role": k, "model": v.get("model"), "calls": v.get("calls"), "cached": v.get("cached"), "usd": v.get("usd"),
                    "without": missed.get(k, 0)} for k, v in usage.items()],  # without = AI 없이 처리(실패 + 멈춘 뒤 건너뜀)
            "without_ai": sum(missed.values()),
            "used": sum((v.get("calls") or 0) + (v.get("cached") or 0) for v in usage.values()),  # 답을 받은 수 — 0 이면 「AI 씀」이 아님(R4 #12)
            "waiting": sum(v.get("waiting") or 0 for v in usage.values()),
            "usd": None if any(v.get("calls") and v.get("usd") is None for v in usage.values())  # 값 모르는 모델(url) — $0 이 아니라 모름
            else round(sum(v.get("usd") or 0 for v in usage.values()), 4),
            "rechunk": {k: (meta.get("content") or {}).get("checks", {}).get(k) for k in ("units", "failed_units", "failed", "fixed")}}


def ai_parts(meta: dict) -> list[str]:
    """AI 를 실제로 부른 자리(meta.ai_usage — 캐시에서 꺼낸 것 포함) · 「분류」 = 생김새 투표"""
    return [f"{role}({v.get('model')})" for role, v in (meta.get("ai_usage") or {}).items() if v.get("calls") or v.get("cached")]


def flow(meta: dict, rows: list[dict], q: dict, pages_: list[dict], model: str = "") -> list[dict]:
    """맨 위 「어떻게 처리했나」 — 단계마다 본 것(saw) → 고른 것(chose) · 규칙 · 장부 상태 · 한 줄 설명(why)"""
    k, prof = cards(meta, rows, q, pages_), meta.get("profile") or {}
    kind, parse, sel = prof.get("kind") or {}, prof.get("parse") or {}, meta.get("selection") or {}
    lang = ", ".join(LANGS.get(x, x) for x in meta.get("ocr_lang") or []) or "—"
    ai = ai_parts(meta)
    content = meta.get("content") or {}
    checks, cover = content.get("checks") or {}, meta.get("coverage") or {}
    status = lambda r: (ledger.BY_ID.get(r) or {}).get("status")
    tok = [c["tokens"] for c in rows]
    return [
        {"title": "읽기", "saw": " · ".join(x for x in (Path(meta["source"]).suffix.lstrip(".").upper(), f"{k['pages']}쪽" if k["pages"] else None,
                                                    f"{fmt_n(k['tokens'])} 토큰", k["language"]) if x),
         "chose": f"Docling {meta.get('docling', '—')} · " + (f"OCR 언어 {lang}{' (자동)' if meta.get('ocr_lang_auto') else ''}" if meta.get("ocr_lang") else "OCR 안 씀(글자 그대로)"),
         "why": f"AI: {', '.join(ai) if ai else '안 씀(무료)'} · " + (f"원본 글 대조 글자 {pct(parse['chars'])} · 숫자 {pct(parse.get('numbers'))}"
                                                                     if parse.get("chars") is not None else "원본 글 대조 없음(글자층 없는 형식)")},
        {"title": "문서 판별", "saw": f"레이아웃 {k['layout'] or '—'} ({kind.get('by') or '—'}{' · 확실' if kind.get('sure') else ' · 불확실'})",
         "chose": "조항식 문서 — 조항 규칙(K12)을 씀" if content.get("clause_doc") else "조항식 아님 — 조항 규칙(K12) 안 씀",
         "why": "문서 종류로 방식을 바꾸는 규칙은 꺼 둠(분류 검증 부족) — 레이아웃은 조항 여부 판단에만 씀"},
        {"title": "방식 고르기", "saw": f"요청 {sel.get('asked') or '없음(정책 기본)'}", "chose": k["method_label"] or k["method"],
         "rule": sel.get("rule"), "status": status(sel.get("rule")),
         "why": (sel.get("why") or "") + (" · 대체: " + " / ".join(k["chain"]) if k["chain"] else " · 대체 없음")},
        {"title": "내용 종류 나누기 · 규칙", "saw": " · ".join(f"{KINDS.get(b, b)} {n}" for b, n in (content.get("blocks") or {}).items()) or "내용 종류 나누기 없음(한 규칙으로 자름)",
         "chose": f"내용 종류마다 규칙 {len(rules(meta))}개 — 바로 아래 표", "why": "크기 숫자(128 · 256 · 384 …)는 따로 측정한 값이 아니라 가정"},
        {"title": "자른 뒤 검사", "saw": f"구조 단위 {fmt_n(checks.get('units'))}개 · 원본 글 포함률 조각 {pct(cover.get('pieces'))} · 단위 {pct(cover.get('units'))}",
         "chose": f"다시 자른 단위 {fmt_n(checks.get('failed_units') or 0)}개", "why": "품질 점검 " + " · ".join(f"{s} {n}" for s, n in k["quality"].items() if n)},
        {"title": "검색 준비", "saw": f"청크 {fmt_n(len(rows))}개 · 평균 {round(sum(tok) / len(tok)) if tok else 0} · 최대 {max(tok, default=0)} 토큰",
         "chose": f"임베딩 {model}", "why": result_search.widen(meta)},
    ]


def pct(v) -> str:
    return f"{v * 100:.1f}%" if isinstance(v, (int, float)) else "—"


def fmt_n(v) -> str:
    return f"{v:,}" if isinstance(v, int) else "—"


def export(folder: Path, stem: str, out_root: Path = OUT, embed=None) -> Path | None:
    """한 문서 → <out_root>/<이름>/run.json. 원본 위치(docling.json)가 없으면 건너뜀(None) · embed = 임베더를 돌려주는 함수(시험지 있을 때만 부름)"""
    meta = json.loads((folder / f"{stem}.meta.json").read_text(encoding="utf-8"))
    if meta.get("method") == current.TABLE:  # 표 목록 길(C1 · 정형 CSV · 큰 엑셀) — docling.json 없음
        return export_table.export(folder, stem, meta, out_root)
    saved = folder / (meta.get("docling_json") or f"{stem}.docling.json")
    if not saved.exists():
        print(messages.t("export_skip", stem=stem))
        return None
    doc = DoclingDocument.load_from_json(saved)
    out = place(out_root, stem, meta["source"])
    pages_ = pages(doc, ROOT / meta["source"], out)
    status = {r["rule"]: r["status"] for r in (meta.get("plan") or {}).get("content_rules", [])}
    raw = read_lines(folder / f"{stem}.chunks.jsonl")
    rows = chunks(raw, doc, status)
    q = json.loads((folder / f"{stem}.quality.json").read_text(encoding="utf-8")) if (folder / f"{stem}.quality.json").exists() else {}
    method = {"label": meta.get("method_label") or meta.get("method"), "source": "파이프라인", "name": meta.get("method"),
              "desc": meta.get("selection", {}).get("why", ""), "params": {}, "size": max((c["piece_size"] or 0 for c in rows), default=0) or 512}
    result = {"meta": {"name": stem, "source": meta["source"], "created": meta.get("created"), "docling": meta.get("docling"),
                       "tokenizer": meta.get("tokenizer"), "max_tokens": method["size"], "profile": {"형식": Path(meta["source"]).suffix.lstrip(".")}},
              "pages": pages_, "elements": source_map.elements(doc), "result": {
                  "cards": cards(meta, rows, q, pages_), "flow": flow(meta, rows, q, pages_, result_search.model_of(folder / f"{stem}.meta.json")), "steps": steps(meta), "rules": rules(meta),
                  "search": result_search.build(folder / f"{stem}.meta.json", meta, raw, embed or default_embed),
                  "quality": quality_rows(q), "read_check": meta.get("read_check") or [],
                  "changes": (ch := read_lines(folder / f"{stem}.changes.jsonl"))[:50], "changes_total": len(ch), "folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder)},
              "strategies": {"result": {"method": method, "chunks": rows, "uncovered": source_map.uncovered(doc, rows),
                                        "stats": stats([c["tokens"] for c in rows], method["size"])}}}
    (out / "run.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return out


def write_index(out_root: Path = OUT) -> dict:
    out_root.mkdir(parents=True, exist_ok=True)  # 처음 · 내보낸 문서가 없어도 빈 목록으로
    runs = []
    for f in sorted(out_root.glob("*/run.json")):
        m = json.loads(f.read_text(encoding="utf-8"))["meta"]
        runs.append({"id": f.parent.name, "name": m["name"], "source": m["source"].removeprefix("data/raw/")})
    index = {"runs": runs, "current": current.CURRENT, "lang": messages.ui_lang()}  # current = 맨 위 카드 · lang = 화면 언어(viewer/i18n.js)
    (out_root / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


_EMBED = {}


def default_embed():
    """BGE-M3 는 시험지가 있는 문서를 처음 만날 때 한 번만 읽음"""
    import embedder
    _EMBED["e"] = _EMBED.get("e") or embedder.Embedder(strat.SEMANTIC_MODEL)
    return _EMBED["e"]


def main(folders: list[str]) -> None:
    for name in folders:
        folder = Path(name).resolve()
        for meta in sorted(folder.rglob("*.meta.json")):
            done = export(meta.parent, meta.name.removesuffix(".meta.json"))
            if done:
                print(f"{done.relative_to(ROOT)}")
    print(messages.t("export_done", n=len(write_index()["runs"])))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(messages.t("export_usage"))
    main(sys.argv[1:])
