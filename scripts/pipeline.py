"""범용 청킹 파이프라인 — 문서 파일 하나를 넣으면 청크 파일(JSONL) 하나가 나온다.

실행: uv run python scripts/pipeline.py <파일> [--ocr-lang iso:ko] [--method <모드>] [--policy-file <정책.json>] [--ai] [--scans claude|none] [--formulas claude|docling] [--pictures claude|none] [--classify vote|rules] [--pages-from <짝 PDF>] [--out <폴더>]
- 변환: Docling 이 확장자에 맞게 읽는다(PDF · Word · PowerPoint · 엑셀 · HTML …). PDF · 그림 파일은 OCR 언어가 필요 —
  --ocr-lang 을 안 주면 글자층(없으면 첫 스캔 쪽 OCR)의 문자로 스스로 정함(`lang_guess` · 무료 · 까닭은 meta 의 ocr_lang_auto)
- 정리: `cleaner.clean` 이 Docling 결과를 고친다(빈 수식 글 · 머리말로 빠진 서식 제목)
- AI: 저장된 설정을 따름(settings.py · 처음 터미널에서 한 번 물음 · 못 물으면 무료) — --ai / --no-ai 는 이번 실행만 · 켜면 아래 유료 단계(스캔 · 수식 · 그림 · 분류 투표)를 모두 · 단계마다 따로 줘도 됨(`ai.choose`)
- 스캔 쪽(--ai): PDF 에서 글자층 없는 쪽은 Claude Haiku 5.5 high 가 쪽 그림을 보고 Docling 글 칸마다 글을 고친다(유료 · `scan_read`).
  요소 번호는 그대로 · 막히거나 키가 없거나 --scans none 이면 OCR 글 그대로 · 결과는 meta 의 scans
- 수식(--ai): PDF 에 수식이 있으면 Claude Haiku 5.5 가 쪽 그림에서 다시 읽는다(유료 · `formula_read` · T32 103개 틀림 0).
  키가 없거나 --formulas docling 이면 Docling 글 그대로 · 결과는 meta 의 formulas
- 그림(--ai): 그림마다 Claude Haiku 5.5 high 가 설명을 쓰고 누운 그림은 세워서 다시 쓴다(유료 · `picture_read` · T34~T37).
  설명은 그림 요소에 붙어 모든 청킹 방식에 들어감 · 설명이 없는 그림은 그림 속 글(Docling · 무료)을 대신 넣음 · 결과는 meta 의 pictures
- 쪽 번호: 워드는 쪽이 없음 — 같은 내용의 PDF 를 --pages-from 으로 주면 그 PDF 에서 빌려 옴(`docx_pages` · 결과는 meta 의 pages_from)
- 고르기: --method 가 없으면 Router(`route.py` · 정책 `policy.py`)가 정함 — 기본 `adaptive@v1`(적응형 · K18) → 1차 Fallback `layered@128`(두 층 · K3) → 최종 `fixed@256` · 결정 기록은 meta 의 plan.
  사용자가 고를 수 있는 것(--method · 정책 파일 · batch 같음 — policy.allowed): adaptive@v1 · layered@128 · fixed|recursive|mixed@128|256|512|1024. 옛 비교 실험 방식(hybrid · semantic 등)은 막음(2026-12-11) — run() 은 실험 도구용으로 아무 방식이나 받음
  `mixed@128`(표 통째 + 글 Recursive 128)은 찾은 조각 앞뒤 한 조각씩 붙여 넘김 · `layered@128` 단위는 <이름>.units.jsonl, 검색이 단위 핵심 + 같은 절 384까지 조립(내부 기록)
- Fallback: 고른 방식이 문서에 안 맞거나 자르다 실패하면(두 층은 정보 누락 검사 — 본문 글 99% 미만을 덮으면 실패) 기본값으로 · Docling 변환이 실패하면 글만 뽑아(PDF 글자층 · 글 파일) Recursive 256 으로(글만일 때 고정 256 보다 +3.1%p — 내부 기록). 까닭은 meta 의 selection
- 점검: 읽기 점검표(`read_check`) 경고를 meta 의 read_check 와 화면에
- 결과: <폴더>/<문서 이름>.chunks.jsonl (청크 한 줄씩) + <문서 이름>.meta.json (설정값 · 고른 근거) + (두 층 · 적응형) .units.jsonl 구조 단위 · .blocks.jsonl 블록마다 고른 규칙 · 크기(A5)
  + AI 가 글을 바꿨으면 <문서 이름>.changes.jsonl (스캔 · 수식 칸마다 쪽 · 요소 · 전 · 후 — 검사용)
  + <문서 이름>.docling.json (변환한 문서 — 청크의 refs · at 을 원본 요소 · 글로 되짚음) + <문서 이름>.quality.json (품질 점검표 10항목 · `quality.py`)
- 청크 줄(모든 방식 같은 칸 · 2026-11-28 조각 A): id · embed · send · tokens · headings · refs · pages · (kind) · doc_id(sha256) · source · format · method · labels · at · ai_edited
"""

import argparse
import json
import unicodedata
from pathlib import Path

from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer

import ai
import ai_breaker
import cache_trim
import convert_cache
from messages import t, word
import convert_docling
import current
import doc_profile
import docx_pages
import enrich
import figure_model
import figures
import html_chrome
import lang_guess
import layered
import policy
import read_check
import repair
import route
import search_title
import rules
import strategies as strat
import tables
from convert_docling import OCR_SUFFIXES, convert, ocr_engine, pdf_chars  # noqa: F401 — pipeline.convert 로도 부름
from source_map import doc_items, elements
convert = convert_cache.cached(convert)  # 같은 파일 · 설정이면 다시 변환 안 함(조각 P · CHUNKING_LAB_DOCLING_CACHE)
from metrics import chars, item_text, ocr_share
from plain import TEXT_FILES, plain_rows, plain_text  # noqa: F401 — 글만 뽑기(Fallback ②) · pipeline.plain_text 로도 부름
from chunk_records import ai_refs, doc_fields, given_at, pages, records  # noqa: F401 — 청크 줄(pipeline.records 로도 부름)
import pipeline_files
from pipeline_files import revision, write  # noqa: F401 — 결과 파일 쓰기(나눈 파일 · pipeline.write 로도 부름)

DEFAULT_METHOD, FALLBACK_METHOD, PLAIN_METHOD = current.DEFAULT, current.FALLBACK, current.PLAIN  # current.py 한 곳 — 기본(Router 정책 · 적응형) · 최종 Fallback(고정 256)
ROOT = Path(__file__).resolve().parent.parent
TOKENIZER = strat.SEMANTIC_MODEL  # 자르기 · 재기 · 임베딩 기본이 한 모델(export_run.TOKENIZER 와 같은 값)
OUT = ROOT / "experiments" / "pipeline"
EXPAND = {"mixed": {"neighbors": 1, "how": "찾은 조각(id)의 앞뒤 조각(id−1 · id+1)을 함께 넘김 — 7~10단계에서 잰 쓰는 법"},
          "layered": {"assemble": "layered", "fill": layered.FILL, "how": "찾은 조각의 단위 핵심(글 · 수식은 단위 통째 · 표는 그 행 묶음) + 같은 절 앞뒤 조각을 384토큰까지 — "
                      "단위는 units 파일(layered.assembler · 내부 기록)"}}
EXPAND["adaptive"] = EXPAND["layered"]  # 적응형(A3)도 같은 조립 — 단위 크기만 블록마다 다름


def next_fallback(method: str) -> str:
    """적응형 → 두 층(1차 Fallback) · 그 밖 → 고정 256(최종) — 2026-12-02"""
    return current.FIRST_FALLBACK if method.split("@")[0] == "adaptive" else FALLBACK_METHOD


def fall(tokenizer, selection: dict, frm: str, why: str, rule: str) -> tuple[dict, dict]:
    """한 단계 내려감 — selection 의 chain 에 단계마다(어디서 · 무엇으로 · 까닭) 쌓음"""
    to = next_fallback(frm)
    step = {"from": frm, "to": to, "rule": rule, "why": why}
    return strat.one_strategy(tokenizer, to), selection | {"used": to, "fallback": True, "rule": rule, "why": f"{why} → {to}",
                                                          "chain": selection.get("chain", []) + [step]}


def choose(tokenizer, method: str, entry: dict, doc, decision: dict | None = None) -> tuple[dict, dict]:
    """(쓸 방식, 고른 근거) — 근거는 Router 결정(route.mode) · 안 맞으면 멈추지 않고 Fallback(적응형 → 두 층 → 고정 256 · Fallback ①)"""
    why = decision["why"] if decision else "요청한 방식"
    rule = decision["rule"] if decision else rules.METHOD_RULE.get(method, "장부 밖(실험 방식 · 직접 고름)")
    selection = {"asked": method, "used": method, "fallback": False, "rule": rule, "why": why}
    while selection["used"] != FALLBACK_METHOD and (reason := entry["applies"](doc)):
        entry, selection = fall(tokenizer, selection, selection["used"], f"{selection['used']} 적용 안 됨({reason})", "C2")
    return entry, selection


def default_rule() -> None:
    """기본 모드 · Fallback 은 「검증 완료 · 자동」 — 아니면 돌지 않음(policy.check)"""
    policy.check()


def block_opts(used: str, prof: dict, user_policy: dict | None) -> dict:
    """블록 정책 모드(두 층 · 적응형)에 넘길 것 — 생김새 판정(기본 투표)으로 조항식인가 · 정책 파일 content(A5)"""
    if used.split("@")[0] not in ("layered", "adaptive"):
        return {}
    return {"clause": prof["kind"]["layout"] == "clause" and prof["kind"]["sure"], "content": (user_policy or {}).get("content")}


def cut(tokenizer, entry: dict, selection: dict, doc, opts: dict | None = None) -> tuple[dict, dict, dict]:
    """고른 방식으로 자름(opts = block_opts) · 실패하면(예외 · 정보 누락 검사) 한 단계 내려 다시 — 적응형 → 두 층 → 고정 256 · 까닭은 selection(chain)과 읽기 점검"""
    while True:
        try:
            return entry, selection, entry["run"](doc, **(opts or {}) if selection["used"].split("@")[0] in ("layered", "adaptive") else {})
        except Exception as e:  # 최종 Fallback 자체가 실패하면 그대로 올림(숨기지 않음)
            if selection["used"] == FALLBACK_METHOD:
                raise
            entry, selection = fall(tokenizer, selection, selection["used"], f"{selection['used']} 자르기 실패({type(e).__name__}: {str(e)[:200]})", "F2")
            selection["failed"] = True


def check(doc, path: Path, stem: str, done: dict) -> list[str]:
    """읽기 점검표(read_check) — run.json 과 같은 모양을 만들어 넘김"""
    total, layer = sum(chars(item_text(it)) for it in doc_items(doc)), pdf_chars(path)
    share = ocr_share(layer, total) if layer is not None else None
    return read_check.check({"meta": {"name": stem, "ocr_share": share, **done}, "elements": elements(doc)})


def borrowed_pages(doc, pdf: Path | None, ocr_lang: list[str] | None) -> tuple[dict[str, int], dict | None, set]:
    """워드와 같은 내용의 PDF 에서 쪽을 빌려 온다(--pages-from · R3 짝). 없으면 쪽 없음 · 셋째 = 쪽을 실제로 찾은 요소(나머지는 추정)"""
    if pdf is None:
        return {}, None, set()
    pdf_doc, sec, _ = convert(pdf, ocr_lang or [])
    page_of, n, found = docx_pages.pages_from_pdf(doc, pdf_doc)
    return page_of, {"pdf": unicodedata.normalize("NFC", str(pdf)), "pdf_sec": sec, **n}, found


def ocr_language(path: Path, ocr_lang: list[str] | None) -> tuple[list[str] | None, dict | None]:
    """(쓸 OCR 언어, 스스로 정했으면 그 까닭). 준 값이 먼저 · OCR 이 필요 없는 형식은 그대로 · 못 정하면 멈춤(틀린 언어는 글을 조용히 깨뜨림)"""
    if ocr_lang or path.suffix.lower() not in OCR_SUFFIXES:
        return ocr_lang, None
    tag, why = lang_guess.detect(path, convert)
    if not tag:
        tried = why.get("읽어 본 스캔 쪽") or []  # 까닭 사전은 한국어 기록 — 쪽 번호만 알림(R4 #16) · 그림 파일은 없음
        raise SystemExit(t("ocr_unknown", pages=", ".join(map(str, tried)) or "-"))
    print(t("ocr_pick", tag=tag, where=word(why["어디서"])))
    return [tag], why


def strategy_for(method: str) -> tuple:
    """(토크나이저, 방식) — 문서를 변환하기 전에 방식 이름부터 확인(모르면 멈춤)"""
    tokenizer = HuggingFaceTokenizer.from_pretrained(TOKENIZER)
    try:
        return tokenizer, strat.one_strategy(tokenizer, method)
    except KeyError as e:
        raise SystemExit(e.args[0])


def check_args(path: Path, pages_from: Path | None, how_pictures: str = "claude", how_figures: str = "record") -> None:
    if how_pictures == "claude-selective" and how_figures == "none":
        raise SystemExit(t("selective_needs_figures"))
    if not path.is_file():
        raise SystemExit(t("no_file", path=path))
    if pages_from and (path.suffix.lower() != ".docx" or pages_from.suffix.lower() != ".pdf" or not pages_from.is_file()):
        raise SystemExit(t("pages_from_docx", path=pages_from))


def plain_result(path: Path, out: Path, method: str, tokenizer, e: Exception) -> Path:
    """Fallback ②(장부 F1): Docling 변환 실패 → 글만 뽑아 Recursive 256"""
    why = f"{type(e).__name__}: {str(e)[:200]}"
    pieces, how = plain_text(path, why)
    rows = plain_rows(pieces, tokenizer, doc_fields(path, PLAIN_METHOD))
    selection = {"asked": method or "자동", "used": PLAIN_METHOD, "fallback": True, "rule": "F1", "why": f"Docling 변환 실패({why}) → 글만 뽑아({how}) Recursive 256"}
    return write(path, out, rows, {"method": PLAIN_METHOD, "selection": selection, "plan": route.record(None, selection, {}, None, "글만(F1)"),
                                   "read_check": ["Docling 변환 실패 — 글만 뽑음(제목 · 표 · 그림 없음)"] + ([] if rows else ["뽑은 글 0자"])})


def after_convert(doc, read_path: Path, out: Path, stem: str, ocr_lang, how_formulas: str, how_pictures: str, how_repair: str, how_figures: str) -> tuple:
    """변환 뒤 차례: 수식 → 그림 종류(AI 설명보다 먼저 · R4b) → 그림 설명(selective 면 고른 그림만) → 파싱 복구(R2) → 그림 기록 · typed(R4)"""
    read = enrich.formulas(doc, read_path, how_formulas)
    kinds = figures.classify_all(doc, read_path, out, stem) if how_figures != "none" and doc.pictures else []
    described = enrich.pictures(doc, read_path, how_pictures, ocr_lang, figures.needs_vlm(kinds) if how_pictures == "claude-selective" else None)
    repaired, fixes = repair.run(doc, read_path, ocr_lang or [], how_repair)  # 파싱 문제 자리만 복구(원본에 있는 것만)
    figs = figures.finish(doc, kinds, out, stem, how_figures) if kinds else {"pictures": len(doc.pictures), "how": how_figures}
    return read, described, repaired, fixes, figs


def prepare(path: Path, ocr_lang: list[str] | None, method: str | None, user_policy: dict | None, how_figures: str) -> tuple:
    """변환 전에 — 기본값 허가 · AI 사용량 비움 · 방식 · 정책 모드 이름 확인 · OCR 언어 · 그림 분류 켜기 → (토크나이저, 방식, OCR 언어, 스스로 정한 까닭)"""
    default_rule()  # 기본값 허가(규칙 장부)부터
    ai.reset()  # AI 사용량 · 비용은 문서마다(meta 의 ai_usage)
    tokenizer, entry = strategy_for(method or DEFAULT_METHOD)
    for m in policy.modes(user_policy):  # 정책 파일의 모드 이름은 변환 전에 확인(모르면 멈춤)
        strategy_for(m)
    ocr_lang, auto = ocr_language(path, ocr_lang)
    convert_docling.CLASSIFY_PICTURES = how_figures != "none" and figure_model.ready()  # Docling 그림 분류 모델(로컬) — 변환 때 그림마다(R4b)
    convert_docling.PARTIAL.clear()  # 캐시에서 오면 변환을 안 하므로 옛 문서 값이 남지 않게
    return tokenizer, entry, ocr_lang, auto


def route_and_cut(path: Path, method: str | None, tokenizer, entry: dict, doc, prof: dict, user_policy: dict | None) -> tuple:
    """Router 가 모드를 정하고(문서 특징 · 정책) 그 방식으로 자름 — 안 맞거나 실패하면 Fallback(choose · cut)"""
    decision = route.mode(path, method, prof, user_policy)
    if decision["mode"] != (method or DEFAULT_METHOD):
        entry = strat.one_strategy(tokenizer, decision["mode"])
    entry, selection = choose(tokenizer, decision["mode"], entry, doc, decision)
    return decision, *cut(tokenizer, entry, selection, doc, block_opts(selection["used"], prof, user_policy))


def run(path: Path, ocr_lang: list[str] | None, method: str | None = None, out: Path = OUT, how_formulas: str = "docling",
        how_pictures: str = "none", pages_from: Path | None = None, how_scans: str = "none", source_pick: dict | None = None,
        how_repair: str = "rules", how_figures: str = "record", user_policy: dict | None = None, how_classify: str = "rules", ai_mode: dict | None = None) -> Path:
    """기본은 무료(AI 끔 · 공개판) · method 가 None 이면 Router(route.mode)가 문서 특징 · 정책으로 모드를 정함 · 주면 사용자 지정"""
    check_args(path, pages_from, how_pictures, how_figures)
    pipeline_files.not_other(path, out)
    if tables.is_table(path):  # 정형 CSV · 큰 엑셀은 자르지 않음 — batch.py 와 같은 길(규칙 C1)
        tables.write(path, out)
        return out / f"{unicodedata.normalize('NFC', path.stem)}.table.json"
    tokenizer, entry, ocr_lang, auto = prepare(path, ocr_lang, method, user_policy, how_figures)
    try:
        doc, read_path, cleaned, scanned, convert_sec, _ = enrich.convert_upright(path, ocr_lang or [], convert, how_scans)  # 그림 속 글 채우기보다 먼저 · 누운 스캔 쪽은 세워 다시 변환
        from_cache = dict(convert_cache.LAST)  # 이 문서 변환이 캐시에서 왔나(뒤의 --pages-from 변환과 섞이지 않게)
        partial = list(convert_docling.PARTIAL)  # 일부 쪽만 변환됨 — 아래 읽기 점검 경고로
    except Exception as e:  # Fallback ②: 변환 실패 → 글만 뽑아 기본값(까닭은 meta 에 남김 · 화면에도 찍음)
        return plain_result(path, out, method, tokenizer, e)
    finally:
        convert_docling.CLASSIFY_PICTURES = False  # 실험 내보내기 · 다른 변환에는 안 번지게
    try:
        read, described, repaired, fixes, figs = after_convert(doc, read_path, out, unicodedata.normalize("NFC", path.stem), ocr_lang,
                                                               how_formulas, how_pictures, how_repair, how_figures)
    finally:
        enrich.done_with(read_path, path)
    prof = doc_profile.profile(doc, path, tokenizer, vote=how_classify == "vote")  # 자르기 전에 — Router 가 읽음(조각 F 의 기록을 결정 재료로)
    decision, entry, selection, result = route_and_cut(path, method, tokenizer, entry, doc, prof, user_policy)
    page_of, borrowed, found = borrowed_pages(doc, pages_from, ocr_lang)
    used = selection["used"]
    changes = [{"step": "스캔"} | c for c in scanned.pop("바꾼 내용", [])] + [{"step": "수식"} | c for c in read.pop("바꾼 내용", [])] + fixes
    rows = records(result, tokenizer, page_of, doc, doc_fields(path, used), ai_refs(doc, changes), path, set(page_of) - found,
                   {c["ref"] for c in fixes if c.get("ref") and c.get("better")})
    warnings = check(doc, path, unicodedata.normalize("NFC", path.stem), {"scans": scanned, "formulas": read, "pictures": described}) + ([selection["why"]] if selection.get("failed") else []) + [f"일부 쪽만 변환됨 — {why}" for why in partial]
    prof["uncertain"] = prof["uncertain"] + [f"읽기 점검: {w}" for w in warnings]
    info = {
        "method": used, "method_label": entry["method"]["label"], "selection": selection, "expand": EXPAND.get(used.split("@")[0]),
        "ai_usage": ai.usage(), "ai_mode": ai_mode, "convert_cache": from_cache, "ocr_lang": ocr_lang, "ocr_lang_auto": auto, "ocr_engine": ocr_engine() if path.suffix.lower() in convert_docling.OCR_SUFFIXES else None, "convert_sec": convert_sec, "clean": cleaned,
        "scans": scanned, "formulas": read, "pictures": described, "pages_from": borrowed, "coverage": result.get("coverage"), "content": result.get("content"),
        "read_check": warnings, "profile": prof, "source_pick": source_pick, "repair": repaired, "figures": figs, "web_chrome": html_chrome.report(path),
        "search_title": search_title.pick(doc, path.suffix, used, prof["genre"]["genre"]),  # 임베딩에 넣는 글에만 붙임(S8 · batch.save_vectors)
        "table_cards": tables.side(path, out)}  # 작은 엑셀이면 데이터 시트 표 카드를 옆 문서로(C9)
    info["plan"] = route.record(decision, selection, info, prof, ext=path.suffix.lower())  # 층마다 무엇을 왜 — 설명 가능성(Router · 2026-11-30)
    return write(path, out, rows, info, changes, doc, result.get("units"), result.get("blocks"))


def main() -> None:
    ap = argparse.ArgumentParser(description=t("d_pipeline"))
    ap.add_argument("file", type=Path)
    ap.add_argument("--ocr-lang", action="append", help=t("ocr_lang"))
    ap.add_argument("--method", help=t("method", default=DEFAULT_METHOD, fallback=FALLBACK_METHOD))
    ap.add_argument("--policy-file", type=Path, help=t("policy_file"))
    ap.add_argument("--ai", action=argparse.BooleanOptionalAction, help=t("ai"))
    ap.add_argument("--scans", choices=["claude", "none"], help=t("scans"))
    ap.add_argument("--formulas", choices=["claude", "docling"], help=t("formulas"))
    ap.add_argument("--pictures", choices=["claude", "claude-selective", "none"], help=t("pictures"))
    ap.add_argument("--repair", choices=repair.HOWS, default="rules", help=t("repair"))
    ap.add_argument("--figures", choices=["record", "typed", "none"], default="record", help=t("figures"))
    ap.add_argument("--classify", choices=["vote", "rules"], help=t("classify"))
    ap.add_argument("--pages-from", type=Path, help=t("pages_from"))
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    ai.choose(a)
    ai.scope_tasks(a.file)
    cache_trim.trim_all()
    chunks = run(a.file, a.ocr_lang, a.method, a.out, a.formulas, a.pictures, a.pages_from, a.scans, how_repair=a.repair, how_figures=a.figures,
                 user_policy=policy.load(a.policy_file, a.method), how_classify=a.classify, ai_mode=a.ai_mode)
    if chunks.name.endswith(".table.json"):
        print(t("doc_table", path=chunks))
        return
    info = json.loads(chunks.with_name(chunks.name.replace(".chunks.jsonl", ".meta.json")).read_text(encoding="utf-8"))
    if ai.app_on() and (n := ai.app_pending()):
        print(t("app_todo", n=n, dir=ai.tasks_dir()))
    if line := ai_breaker.summary(info.get("ai_usage")):
        print(line)
    print(t("doc_done", path=chunks, n=info["chunks"], method=info["method"], why=word(info["selection"]["why"])))


if __name__ == "__main__":
    main()
