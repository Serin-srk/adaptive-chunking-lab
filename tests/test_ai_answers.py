"""AI 답이 성공인지 확인한 뒤에만 쓰고 저장한다(2026-12-14 Codex R4 #2) — 거절 · 길이 한도로 잘림 · 빈 답은 실패"""
import json

import pytest

import ai


def claude_says(monkeypatch, stop: str, text: str = "x^2"):
    def describe(png, prompt, key, model, effort, limit):
        return {"text": text, "stop": stop, "in_tokens": 1, "out_tokens": 1}
    monkeypatch.setattr("picture_claude.describe", describe)


@pytest.mark.parametrize("stop, text, error", [("refusal", "(거절: cyber)", ai.Blocked), ("max_tokens", "x^2 + ", ai.Truncated),
                                               ("end_turn", "", ai.Blocked)])
def test_refused_cut_or_empty_answers_fail_and_are_not_cached(monkeypatch, tmp_path, stop, text, error):
    monkeypatch.setattr(ai, "CACHE", str(tmp_path))
    claude_says(monkeypatch, stop, text)
    with pytest.raises(error):
        ai.call("수식", b"png", "read", "k")
    assert not list(tmp_path.rglob("*.json"))                       # 다음 실행에서 다시 물음
    assert ai.usage()["수식"]["failed"] == 1


def test_cut_answer_is_a_value_error_so_scan_pages_split_and_ask_again():
    assert issubclass(ai.Truncated, ValueError)                      # scan_read.ask_cells 가 ValueError 면 반씩 나눠 다시


def test_good_answer_is_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(ai, "CACHE", str(tmp_path))
    claude_says(monkeypatch, "end_turn")
    assert ai.call("수식", b"png", "read", "k")["text"] == "x^2"
    assert [json.loads(p.read_text())["text"] for p in tmp_path.rglob("*.json")] == ["x^2"]


@pytest.mark.parametrize("finish, error", [("MAX_TOKENS", ai.Truncated), ("STOP", ai.Blocked)])
def test_gemini_cut_or_empty_answers_fail(monkeypatch, finish, error):
    monkeypatch.setitem(ai.ROLES, "그림", {**ai.ROLES["그림"], "회사": "gemini", "모델": "g", "effort": "minimal", "상한": 10})
    monkeypatch.setattr(ai, "gemini_describe", lambda *a: {"text": "half" if finish == "MAX_TOKENS" else "", "finish": finish,
                                                           "in_tokens": 1, "out_tokens": 1})
    with pytest.raises(error):
        ai.call("그림", b"png", "q", "k")


def test_result_card_says_no_answers_and_unknown_cost():
    """R4 #12 — 모두 실패하면 「AI 씀 · $0」이 아니라 답 0 · 값 모르는 모델(url)은 비용 None(화면 「비용 모름」)"""
    import export_result
    meta = {"source": "a.pdf", "ai_usage": {"그림": {"model": "m", "calls": 0, "cached": 0, "failed": 3, "usd": 0.0}}}
    c = export_result.cards(meta, [], {}, [])
    assert c["used"] == 0 and c["without_ai"] == 3 and c["usd"] == 0.0
    meta["ai_usage"]["그림"] |= {"calls": 2, "usd": None}
    assert export_result.cards(meta, [], {}, [])["usd"] is None
