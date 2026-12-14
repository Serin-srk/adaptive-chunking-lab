"""결과 화면 영어 바꾸기(viewer/i18n.js) — node 로 tr() 을 직접 불러 봄(브라우저 없이). node 가 없으면 건너뜀."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "viewer" / "i18n.js"
STUB = "globalThis.Node={TEXT_NODE:3,ELEMENT_NODE:1};globalThis.MutationObserver=class{observe(){}};globalThis.fetch=()=>new Promise(()=>{});"


def tr_all(texts: list[str]) -> list[str]:
    code = STUB + JS.read_text(encoding="utf-8") + f"\nconsole.log(JSON.stringify({json.dumps(texts, ensure_ascii=False)}.map(tr)));"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_screen_words_become_english_and_document_text_stays():
    got = tr_all([
        "질문 12개 중 9개에서 답의 근거를 모두 찾음",   # 틀
        "청크 밖 · 쪽 머리말 · 서울특별시 조례",          # 조각마다 — 문서 글은 그대로
        "단위 통째 · 조각 128",                          # 「단위 …」 틀이 「 · 」 너머를 먹지 않음
        "영어 워드 문서를 청크 ",                        # 앞뒤 빈칸은 그대로
        "▸ 처리 단계 — 단계마다 본 것과 고른 것",
        "공사의 자본금은 시가 전액 출자한다",              # 사전에 없는 문서 글
        "경고 3",
    ])
    assert got == [
        "Found all the evidence for 9 of 12 questions",
        "Outside chunks · Page header · 서울특별시 조례",
        "whole unit · piece 128",
        "Split the English Word document into ",
        "▸ Processing steps — what each step saw and chose",
        "공사의 자본금은 시가 전액 출자한다",
        "Warning 3",
    ]


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_size_counts_missing_places_and_fallback_words_become_english():
    """2026-12-13 공개 전 점검에서 영어 화면에 남던 것 — 시트 · 슬라이드 수 · 빠진 자리 · 폴더 없음 · 빈 요소"""
    got = tr_all(["엑셀 · 시트 46개", "파워포인트 · 슬라이드 45장", "빠진 자리: 슬라이드 2 — 순 서 1. 제정목적",
                  "빠진 자리: 문단 12", "빠진 자리: 슬라이드 4 노트 — 메모", "기타", "(글 없음)", "표 3"])
    assert got == ["Excel · 46 sheets", "PowerPoint · 45 slides", "missing at: slide 2 — 순 서 1. 제정목적",
                   "missing at: paragraph 12", "missing at: slide 4 notes — 메모", "Other", "(no text)", "Table 3"]


def test_screen_text_is_never_put_inside_document_text_spots():
    """문서 본문 칸(i18n SKIP — el-line · chunk-heading · chunk-preview · ask-q)엔 번역이 안 됨 → 화면이 쓴 한국어 글을 넣지 않음"""
    call = re.compile(r'class: "(?:el-line|chunk-heading|chunk-preview|ask-q)" \}, ([^)]*)\)')  # 그 칸에 넣는 글
    bad = [f"{f.name}:{i}" for f in JS.parent.glob("*.js") if f.name != "i18n.js"
           for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
           for arg in call.findall(line.split("//")[0]) if re.search(r"[가-힣]", arg)]
    assert bad == []


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_every_label_and_tooltip_in_the_page_becomes_english():
    """index.html 의 aria-label · title · placeholder — 화면 읽기 프로그램과 마우스 올림 글도 영어로(2026-12-13 「문서 목록」이 남았음)"""
    html = (JS.parent / "index.html").read_text(encoding="utf-8")
    attrs = sorted(set(re.findall(r'(?:aria-label|title|placeholder)="([^"]*[가-힣][^"]*)"', html)))
    assert [a for a, en in zip(attrs, tr_all(attrs)) if re.search(r"[가-힣]", en)] == []


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_summary_line_reads_naturally():
    """2026-12-14 맨 위 한 줄 — 「2쪽짜리 영어 PDF 문서를」 · 쪽 수는 p. 가 아니라 pages"""
    got = tr_all(["2쪽짜리 한국어 PDF 문서를 청크", "슬라이드 45장짜리 파워포인트 문서를 청크", "웹 페이지 문서를 청크", "2쪽", "1쪽"])
    assert got == ["Split the 2-page Korean PDF document into", "Split the 45-slide PowerPoint document into",
                   "Split the Web page document into", "2 pages", "1 page"]


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_old_step_names_in_earlier_results_show_new_words_in_both_languages():
    """2026-12-14 이름을 바꾼 처리 단계 — 그 전 결과(meta 에 옛 이름)도 새 한국어 · 영어로"""
    import sys
    sys.path.insert(0, str(JS.parents[1] / "scripts"))
    import export_result
    old = list(export_result.RENAMED)
    rows = export_result.steps({"plan": {"parsing": [{"step": n, "applies": False, "why": "-"} for n in old[:4]]}})
    new = [r["step"] for r in rows[:4]]
    assert new == [export_result.RENAMED[n] for n in old[:4]]
    assert not any(re.search(r"[가-힣]", e) for e in tr_all(new + [export_result.RENAMED[old[4]]]))


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_processed_without_ai_is_translated():
    assert tr_all(["AI 없이 처리 3곳", "그림 · claude-haiku-5-5 · 요청 4번 · AI 없이 처리 2곳", "요청 5번(저장된 답 2)"]) == [
        "processed without AI: 3", "Figure · claude-haiku-5-5 · 4 calls · processed without AI: 2", "5 calls (2 cached answers)"]


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_fallback_reasons_for_ai_failures_are_translated():
    """품질 점검 「대체 방식」 이유(quality_meta · read_check 기록) — 영어 화면에 한국어가 남지 않게(R3)"""
    assert tr_all(["이유: pictures AI 실패 1", "이유: classify AI 실패 2", "이유: 스캔 쪽 AI 실패 3개"]) == [
        "reason: 1 AI failures (pictures)", "reason: 2 AI failures (classification)", "reason: 3 AI failures (scanned pages)"]


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_ai_states_and_unknown_cost_are_translated():
    """R4 #12 · #10 — 답 못 받음 · 앱 기다림 · 비용 모름 · 키 없음도 영어로"""
    assert tr_all(["AI 씀 · $0.012", "AI 씀 · 비용 모름", "AI 사용 — 비용 모름", "AI 답 못 받음", "AI 앱 답 기다림 3곳",
                   "이유: pictures AI 키 없음"]) == [
        "AI used · $0.012", "AI used · cost unknown", "AI used — cost unknown", "AI gave no answers", "waiting for your AI app: 3",
        "reason: no AI key (pictures)"]


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_why_ai_was_not_used_is_translated():
    """R4 #16 — 키가 없어 건너뜀 · 분류 AI 를 못 부름도 영어로"""
    assert tr_all(["읽기 안 함(Claude 키 없음)", "설명 안 함(Claude 키 없음)", "레이아웃 줄글 (layout_class 규칙(AI 못 부름) · 불확실)",
                   "임베딩 없음(청킹만)"]) == [
        "read: skipped (no Claude key)", "description: skipped (no Claude key)",
        "layout running text (layout_class rules (AI could not be called) · unsure)", "embedding none (chunking only)"]
