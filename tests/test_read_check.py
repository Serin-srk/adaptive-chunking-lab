"""읽기 점검표 — 경고마다 잡히고, 멀쩡한 문서는 조용한지."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import read_check as rc  # noqa: E402


def el(label, text="x"):
    return {"ref": f"#/texts/{label}", "label": label, "text": text}


def run(elements, **meta):
    return {"meta": {"name": "doc", **meta}, "elements": elements}


def test_clean_document_is_ok():
    r = run([el("title", "Report"), el("section_header", "1. Scope")] + [el("text")] * 300,
            scans={"읽은 쪽": 0, "누운 쪽": 0, "실패": 0}, ocr_share=0.0)
    assert rc.check(r) == [] and rc.line(r).endswith("OK")


def test_each_problem_is_reported():
    talk = el("formula", "x = 1 Wait, I must transcribe exactly what is visible")
    r = run([talk] + [el("section_header", "가" * 200)] * 3 + [el("section_header", "제1조")] * 2,
            scans={"누운 쪽": 2, "실패": 1, "읽은 쪽": 0, "못 읽은 칸": 4}, formulas={"실패": 3}, pictures={"실패": 0}, ocr_share=0.8)
    got = " | ".join(rc.check(r))
    for part in ("누운 스캔 쪽 2개", "못 읽은 칸 4개", "스캔 쪽 AI 실패 1개", "수식 AI 실패 3개", "수식에 모델 혼잣말 1개",
                 "80% 가 OCR", "제목 5개 중 3개가 150자 넘음"):
        assert part in got
    assert "그림 AI 실패" not in got


def test_ocr_heavy_but_read_by_ai_is_fine_and_missing_headings_are_flagged():
    assert rc.check(run([el("text")] * 5, scans={"읽은 쪽": 33}, ocr_share=1.0)) == []   # 스캔을 AI 가 읽었으면 경고 없음
    assert rc.check(run([el("text")] * 201)) == ["본문 요소 201개에 제목 0개 — 제목이 안 잡힘"]
    assert rc.check(run([el("text")] * 200)) == []                                          # 짧은 문서는 제목 없어도 됨
    assert rc.check(run([])) == ["요소 0개 — 읽은 글이 없음"]
