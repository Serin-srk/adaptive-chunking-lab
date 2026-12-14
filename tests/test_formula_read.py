"""파이프라인 수식 읽기 — 읽은 글 넣기 · 다시 읽기 · 키 없을 때"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import formula_read as fr  # noqa: E402


def job(index, root, box=(0, 0, 1, 1), text="docling"):
    return {"item": NS(text=text), "page": 3, "index": index, "root": root, "box": box}


def test_reading_replaces_text_and_failure_keeps_docling_text():
    a, b = job(0, 0), job(1, 1)
    n = fr.apply_readings([a, b], {(3, 0): "$x=1$", (3, 1): None})
    assert (a["item"].text, b["item"].text) == ("$x=1$", "docling") and n == {"읽음": 1, "합쳐 읽음": 0, "실패": 1,
                                                                                 "바꾼 내용": [{"page": 3, "ref": None, "before": "docling", "after": "$x=1$"}]}


def test_merged_box_is_emptied_only_when_its_group_was_read():
    root, member = job(0, 0), job(1, 0, box=None)
    fr.apply_readings([root, member], {(3, 0): "$x$"})
    assert member["item"].text == ""                     # 대표 답에 들어 있음 — 두 번 안 넣음
    root2, member2 = job(0, 0), job(1, 0, box=None)
    fr.apply_readings([root2, member2], {(3, 0): None})
    assert member2["item"].text == "docling"             # 대표가 못 읽었으면 Docling 글이라도 남김


def test_read_job_retries_once_with_the_crop_the_reason_names(monkeypatch):
    seen = []

    def fake(png, *a):
        seen.append(png)
        return {"text": "FORMULA: = a + b" if png == b"box" else "FORMULA: P_t = a + b", "stop": "end_turn"}
    monkeypatch.setattr("ai.call", lambda role, png, *a: fake(png, *a))  # 수식은 ai.ROLES["수식"] 으로 부름
    got = fr.read_job({"box": b"box", "wide": b"wide", "left": b"left"}, "", "k")
    assert seen == [b"box", b"left"] and got == {"text": "$P_t = a + b$", "retried": "left", "stop": "end_turn"}


def test_empty_retry_keeps_the_first_answer(monkeypatch):
    monkeypatch.setattr("ai.call", lambda role, png, *a: {"text": "FORMULA: x[?]" if png == b"box" else "", "stop": "max_tokens"})
    assert fr.read_job({"box": b"box", "wide": b"wide", "left": b"left"}, "", "k")["text"] == "$x[?]$"


def test_pipeline_goes_on_with_docling_text_when_there_is_no_key(monkeypatch):
    import enrich
    import gemini_key

    def no_key():
        raise SystemExit("키가 없습니다")
    monkeypatch.setattr(gemini_key, "claude_key", no_key)
    doc = NS(texts=[NS(label="formula")])
    assert enrich.formulas(doc, Path("a.pdf"), "claude") == {"읽기": "안 함(Claude 키 없음)"}
    assert enrich.formulas(doc, Path("a.docx"), "claude") == {"읽기": "안 함"}   # 워드 수식은 원본 글이 있음
    assert enrich.formulas(doc, Path("a.pdf"), "docling") == {"읽기": "안 함"}


def test_ai_used_names_only_models_that_were_called():
    import enrich
    assert enrich.ai_used({"모델": "claude-haiku-5-5 medium", "수식": 3}, {"모델": "claude-haiku-5-5 high", "설명함": 2}) == \
        {"수식 읽기": "claude-haiku-5-5 medium", "그림 설명": "claude-haiku-5-5 high"}
    assert enrich.ai_used({"읽기": "안 함"}, {"모델": "claude-haiku-5-5 high", "설명함": 0}) == {}


def test_model_self_talk_inside_an_answer_is_dropped():
    # 2026-11-26 Manual de Subastas #/texts/390: 답 안에 모델의 혼잣말이 들어가 청크 글이 됨
    reply = ("FORMULA: FI = (FTC \\times 0.70) + (FTC \\times FIUS \\times 0.20) + (FIMX \\times 0.10) "
             "Wait, I must transcribe exactly what is visible: the third term is FIMX as shown.\n"
             "FORMULA: FI = (FTC \\times 0.70) + (FTC \\times FIUS \\times 0.20) + (FIMX \\times 0.10)")
    assert fr.render(fr.parse_reply(reply)) == "$FI = (FTC \\times 0.70) + (FTC \\times FIUS \\times 0.20) + (FIMX \\times 0.10)$"
    only = "FORMULA: x = 1 Actually, let me re-read the subscript."   # 혼잣말 든 조각뿐이면 혼잣말 앞까지만
    assert fr.render(fr.parse_reply(only)) == "$x = 1$"
    assert fr.parse_reply("TEXT: Let x be the price.\nFORMULA: y = 2x")[0]["text"] == "Let x be the price."  # 본문 「Let」은 그대로
