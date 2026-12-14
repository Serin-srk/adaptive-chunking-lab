"""문서 특성 분석(Document Profiler · 조각 F) — 파이프라인이 문서마다 meta 의 `profile` 에 기록만 한다.

**규칙 기반 · 무료 · AI 안 부름** · 방식 고르기는 바꾸지 않음(selection 그대로) — 처리 전략 후보는 규칙 장부(rules.py)의 상태와 함께 적기만.
재사용: 생김새 4칸 `layout_class` · 문자 체계 `lang_guess` · 파싱 누락 · 스캔 쪽 `quality.parse_check` · 제목 단계 `locations.heading_paths`.
AI 가 필요할 수 있는 곳(생김새가 애매함 등)은 uncertain 에 까닭만 — 디시젼 분류기(유료)는 9단계에서 이점이 없어 안 붙임.
"""

import codecs
import zipfile
from collections import Counter
from pathlib import Path

import docx_map
import doc_genre
import layout_class
import lang_guess
import locations
import quality
import rules
import strategies as strat

MIXED_SHARE = 0.10   # 둘째 문자 체계가 글자의 10% 이상이면 혼합 언어(가정 · lang_guess 의 한글 10% 문턱과 같은 값)
FAMILY = {".pdf": "pdf", ".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".html": "html", ".htm": "html",
          ".md": "text", ".txt": "text", ".csv": "text", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".tif": "tiff", ".tiff": "tiff"}
MAGIC = [(b"%PDF", "pdf"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpeg"), (b"II*\x00", "tiff"), (b"MM\x00*", "tiff")]
ZIPPED = {"word/": "docx", "ppt/": "pptx", "xl/": "xlsx"}


def actual_format(path: Path) -> str:
    """파일 앞 바이트 · zip 안 폴더로 본 실제 형식 — 확장자와 다르면 profile.file.match = False"""
    head = path.read_bytes()[:512]
    for sig, kind in MAGIC:
        if head.startswith(sig):
            return kind
    if head.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(path).namelist()
        except zipfile.BadZipFile:
            return "zip(깨짐)"
        return next((kind for pre, kind in ZIPPED.items() if any(n.startswith(pre) for n in names)), "zip")
    low = head.lower().lstrip()
    if low.startswith((b"<!doctype html", b"<html")) or b"<html" in low:
        return "html"
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head, final=False)  # 512바이트 끝에서 잘린 한글 한 글자는 봐줌
        return "text"
    except UnicodeDecodeError:
        return "알 수 없음"


def language(text: str) -> dict:
    """주 언어(OCR 언어 꼴) · 문자 체계 몫 · 혼합 여부 — 글 앞 20만 자로"""
    tag, why = lang_guess.guess(text[:200_000])
    share = why.get("문자 몫", {})
    top = sorted(share.values(), reverse=True)
    return {"main": tag, "scripts": share, "mixed": len(top) > 1 and top[1] >= MIXED_SHARE}


def composition(spans: list) -> dict:
    """요소 종류마다 글자 몫(본문 글 기준) · 개수"""
    chars, count = Counter(), Counter()
    for s, e, it in spans:
        chars[it.label.value] += e - s
        count[it.label.value] += 1
    total = sum(chars.values()) or 1
    return {"chars_share": {k: round(v / total, 3) for k, v in chars.most_common()}, "count": dict(count)}


def structure(doc, spans: list) -> dict:
    paths = locations.heading_paths(doc)
    heads = [it for _, _, it in spans if strat.is_heading(it)]
    levels = Counter(len(paths.get(it.self_ref, [])) for it in heads)
    return {"headings": len(heads), "depth": max(levels, default=0), "by_depth": dict(sorted(levels.items())),
            "clauses": sum(strat.clause_start(it) for _, _, it in spans)}


def complexity(f: dict) -> dict:
    """규칙 점수(가정): 표 몫 30%↑ · 그림 5↑ · 수식 5↑ · 제목 3단계↑ · 50쪽 또는 5만 토큰↑ · 혼합 언어 · 스캔 쪽 — 하나에 1점"""
    signs = {"표가 많음": f["table_share"] >= 0.3, "그림 5개 이상": f["pictures"] >= 5, "수식 5개 이상": f["formulas"] >= 5,
             "제목 3단계 이상": f["depth"] >= 3, "길다": f["pages"] >= 50 or f["tokens"] >= 50_000,
             "혼합 언어": f["mixed"], "스캔 쪽 있음": f["scan_pages"] > 0}
    why = [k for k, v in signs.items() if v]
    return {"level": "낮음" if len(why) <= 1 else "보통" if len(why) <= 3 else "높음", "score": len(why), "why": why}


def candidates(kind: str, ext: str, tokens: int) -> list[dict]:
    """규칙 장부에서 이 문서에 걸리는 전략 규칙 — 자동은 검증 완료만(지금은 K1 기본값)"""
    picks = [("K1", "fixed@256", "기본값")]
    if kind == "clause":
        picks.append(("C4", "mixed@128 · layered@128", "생김새 조항식"))
    if kind == "table" or ext == ".xlsx":
        picks.append(("C7", "mixed@128 · layered@128", "표 위주" if kind == "table" else "엑셀"))
    out = [{"rule": rid, "methods": m, "why": why, "status": rules.BY_ID[rid]["status"], "auto": rules.BY_ID[rid]["auto"]} for rid, m, why in picks]
    if tokens <= layout_class.SHORT_TOKENS:
        out[0]["note"] = f"짧은 문서({tokens}토큰) — 탐색에서 방식 차이 없음(sliceH)"
    return out


def uncertain(sure: bool, parse: dict, lang: dict, scan: list, warnings: list[str]) -> list[str]:
    out = [] if sure else ["생김새 판정이 문턱 가까움 — AI 판정(유료 · 승인)이나 사람 확인 대상"]
    if parse["status"] not in (quality.PASS, quality.NA):
        out.append(f"파싱 점검 {parse['status']}" + (f" — {parse['why']}" if parse.get("why") else ""))
    if lang["main"] is None:
        out.append("언어를 못 정함(글자가 적음)")
    if lang["mixed"]:
        out.append("혼합 언어 — OCR 언어 하나로는 일부가 덜 읽힐 수 있음")
    if scan:
        out.append(f"스캔 쪽 {len(scan)}개 — OCR · AI 글(ai_check 로 숫자 대조)")
    return out + [f"읽기 점검: {w}" for w in warnings]


def profile(doc, path: Path, tokenizer, warnings: list[str] = (), vote: bool = False) -> dict:
    """vote = 생김새를 규칙 · 디시젼 · Haiku 셋 중 둘 투표로(layout_vote · 유료) — 아니면 규칙만(무료)"""
    text, spans = strat.source_text(doc)
    f = layout_class.features(doc, tokenizer)
    kind, sure = layout_class.classify(f)
    voted = {"by": "layout_class 규칙(무료)"}
    if vote:
        import layout_vote
        kind, sure, voted = layout_vote.classify(doc, path, kind, sure)
    parse = quality.parse_check({"source": str(path)}, doc)
    lang, comp, struct = language(text), composition(spans), structure(doc, spans)
    tokens = tokenizer.count_tokens(text) if text else 0
    scan = parse.get("scan_pages") or []
    actual = actual_format(path)
    facts = {"table_share": f["table_share"], "pictures": len(doc.pictures), "formulas": comp["count"].get("formula", 0),
             "depth": struct["depth"], "pages": len(doc.pages), "tokens": tokens, "mixed": lang["mixed"], "scan_pages": len(scan)}
    return {"file": {"ext": path.suffix.lower(), "actual": actual, "match": FAMILY.get(path.suffix.lower()) == actual, "bytes": path.stat().st_size},
            "kind": {"layout": kind, "sure": sure, **voted, "features": f},
            "size": {"pages": len(doc.pages), "chars": len(text), "tokens": tokens, "elements": len(spans)},
            "language": lang, "structure": struct, "composition": comp,
            "scan": {"scan_pages": scan, "needs_ocr": bool(scan) or actual in ("png", "jpeg", "tiff")},
            "complexity": complexity(facts),
            "parse": {k: parse.get(k) for k in ("status", "chars", "numbers", "why") if parse.get(k) is not None}
            | ({"docx_link": docx_map.safe_link(doc, path)["stats"]} if path.suffix.lower() == ".docx" else {}),  # 원본 문단 · 표에 이은 몫(R1)
            "uncertain": uncertain(sure, parse, lang, scan, list(warnings)),
            "candidates": candidates(kind, path.suffix.lower(), tokens), "ai_used": voted["by"].startswith("셋 중 둘"),
            "genre": doc_genre.of_doc(doc)}  # 논문 · 재무 · 기타(무료 · 기록만 · 2026-12-12)

