"""AI 연속 실패 멈춤(ai_breaker · 2026-12-14) — 서비스가 막히면 남은 호출은 보내지 않고 바로 AI 없이"""
import io
import urllib.error

import pytest

import ai
import ai_breaker
import layout_vote

REAL_ASK_BOTH = layout_vote.ask_both  # conftest 가 시험마다 가짜로 바꾸기 전 — 실제 투표 길을 돌리는 시험용


def http(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(b""))


def fake(monkeypatch, answers: list):
    """ask_company 를 차례로 answers(예외면 올림 · 아니면 답) — 실제로 보낸 수를 돌려줌"""
    sent = []

    def ask(r, png, prompt, key):
        a = answers[len(sent)]
        sent.append(a)
        if isinstance(a, Exception):
            raise a
        return {"text": a, "stop": None, "in_tokens": 1, "out_tokens": 1}
    monkeypatch.setattr(ai, "ask_company", ask)
    return sent


def calls(n: int) -> list:
    out = []
    for i in range(n):
        try:
            out.append(ai.call("그림", b"png", f"질문 {i}", "k")["text"])
        except Exception as e:
            out.append(type(e).__name__)
    return out


def test_three_service_failures_stop_the_rest_of_the_run(monkeypatch, capsys):
    sent = fake(monkeypatch, [http(503), urllib.error.URLError("down"), http(401), "ok"])
    assert calls(5) == ["HTTPError", "URLError", "HTTPError", "Unavailable", "Unavailable"]
    assert len(sent) == 3                                    # 멈춘 뒤엔 보내지 않음
    u = ai.usage()["그림"]
    assert (u["failed"], u["skipped"]) == (3, 2)
    from messages import t
    assert capsys.readouterr().err.count(t("ai_breaker_open", n=3)) == 1   # 멈출 때 그 문장 그대로 한 번


def test_success_resets_and_request_only_failures_do_not_count(monkeypatch):
    sent = fake(monkeypatch, [http(503), http(503), "ok", http(503), http(503),
                              ai.Blocked("거름"), http(400), "ok"])
    assert calls(8) == ["HTTPError", "HTTPError", "ok", "HTTPError", "HTTPError", "Blocked", "HTTPError", "ok"]
    assert len(sent) == 8 and "skipped" not in ai.usage()["그림"]   # 성공이 셈을 비움 · 거름 · 400 은 안 셈


def test_zero_turns_it_off(monkeypatch):
    monkeypatch.setattr(ai_breaker, "LIMIT", 0)
    fake(monkeypatch, [http(503)] * 5)
    assert calls(5) == ["HTTPError"] * 5


@pytest.mark.parametrize("e, service", [(http(429), True), (http(529), True), (http(507), True), (http(520), True), (http(404), False), (http(400), False),
                                        (TimeoutError(), True), (ai.Blocked("x"), False), (ValueError(), False)])
def test_which_failures_count(e, service):
    assert ai_breaker.is_service(e) is service


def test_tells_at_once_when_a_call_fails_and_when_it_first_retries(monkeypatch, capsys):
    """끝까지 기다려야 알게 되지 않게 — 처음 다시 시도할 때 한 번 · 끝내 실패하면 그 자리에서"""
    monkeypatch.setattr(ai_breaker.time, "sleep", lambda s: None)
    tries = []

    def urlopen(req, timeout):
        tries.append(1)
        raise http(503)
    monkeypatch.setattr(ai_breaker.urllib.request, "urlopen", urlopen)
    with pytest.raises(urllib.error.HTTPError):
        ai_breaker.call_with_retry("req")
    with pytest.raises(urllib.error.HTTPError):
        ai_breaker.call_with_retry("req")
    err = capsys.readouterr().err
    assert len(tries) == 8 and err.count("⏳") == 1                  # 다시 시도 알림은 실행에 한 번
    fake(monkeypatch, [ai.Blocked("거름")])
    calls(1)
    assert "⚠" in capsys.readouterr().err                            # 그 요청이 실패한 바로 그때


def test_summary_counts_failed_and_skipped():
    usage = {"그림": {"failed": 1, "skipped": 2}, "수식": {"failed": 0}, "스캔": {"calls": 3}}
    assert ai_breaker.without_ai(usage) == {"그림": 3}
    assert "3" in ai_breaker.summary(usage) and ai_breaker.summary({"그림": {"calls": 1}}) is None
    both = ai_breaker.summary({"분류": {"failed": 1}, "분류 디시젼": {"skipped": 1}})
    assert both.count("분류") == 1 and "분류 2" in both                  # 투표 두 자리는 한 이름으로 합침(R3 #6)


def test_vote_without_ai_marks_the_file_for_redo(tmp_path, monkeypatch):
    """그림 · 스캔 · 수식이 없는 문서에서 분류 투표만 AI 없이 → 품질 「대체 방식」 경고 → batch --redo-problems 가 다시(R3 #1)
    · 사용량을 손으로 짓지 않고 실제 투표 길(layout_vote.ask_both → ai.call)을 돌림(R4 #19)"""
    import json

    import batch
    import enrich
    import quality_meta
    monkeypatch.setattr(layout_vote, "ask_both", REAL_ASK_BOTH)
    monkeypatch.setattr(enrich, "has_key", lambda what, role: "k")
    monkeypatch.setattr(ai, "ask_company", lambda *a: (_ for _ in ()).throw(ValueError("깨진 답")))
    monkeypatch.setattr(layout_vote, "decision_body", lambda path, doc: {})
    monkeypatch.setattr(layout_vote, "haiku_input", lambda path, doc: (b"", "q"))
    assert layout_vote.ask_both(None, tmp_path / "a.md")[:2] == (None, None)
    meta = {"ai_usage": ai.usage()}
    got = quality_meta.fallback_check(meta)
    assert got["status"] == "경고" and "classify AI 실패 2" in got["reasons"]
    (tmp_path / "a.quality.json").write_text(json.dumps({"items": {"Fallback": got}}), encoding="utf-8")
    assert batch.problems_of(tmp_path / "a.chunks.jsonl") == "Fallback"
    assert quality_meta.fallback_check({"ai_usage": {"분류": {"calls": 2}}})["status"] == "통과"


FAILED_USAGE = {"그림": {"calls": 1, "failed": 1}}


def test_batch_counts_files_without_ai_and_says_so_at_the_end(tmp_path, monkeypatch, capsys):
    """R3 #5 — batch 가 그런 파일을 세고(run) 끝에 한 줄(main)"""
    import sys
    from types import SimpleNamespace

    import batch
    import cache_trim
    import pipeline
    from messages import t
    src = tmp_path / "in"
    src.mkdir()
    (src / "a.md").write_text("# 제목\n\n본문 한 줄.\n", encoding="utf-8")
    monkeypatch.setattr(batch, "finish", lambda *a: "끝")
    monkeypatch.setattr(batch, "go", lambda con, jobs, outs, a, picks, workers, report:
                        [report(p, {"info": {"ai_usage": FAILED_USAGE}, "sec": 0.0}) for p, _ in jobs])
    a = SimpleNamespace(ocr_lang=None, method=pipeline.DEFAULT_METHOD, formulas="docling", pictures="none", scans="none",
                        classify="rules", out=tmp_path / "out", workers=1, embed="none")
    assert batch.run(src, a)["AI 없이"] == 1
    monkeypatch.setattr(cache_trim, "trim_all", lambda: None)
    for count, said in (({"끝": 1, "건너뜀": 0, "실패": 0, "AI 없이": 1}, True), ({"끝": 1, "건너뜀": 0, "실패": 0}, False)):
        monkeypatch.setattr(batch, "run", lambda folder, a, count=count: count)
        monkeypatch.setattr(sys, "argv", ["batch.py", str(src), "--no-ai", "--embed", "none", "--out", str(tmp_path / "out")])
        batch.main()
        assert (t("batch_without_ai", n=1) in capsys.readouterr().out) is said


def test_pipeline_says_how_many_places_went_without_ai(tmp_path, monkeypatch, capsys):
    """R3 #5 — pipeline 끝 줄"""
    import json
    import sys

    import ai_breaker
    import cache_trim
    import pipeline
    chunks = tmp_path / "a.chunks.jsonl"
    chunks.write_text("", encoding="utf-8")
    meta = {"chunks": 0, "method": "fixed@256", "selection": {"why": "x"}, "ai_usage": FAILED_USAGE}
    (tmp_path / "a.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(pipeline, "run", lambda *a, **k: chunks)
    monkeypatch.setattr(cache_trim, "trim_all", lambda: None)
    monkeypatch.setattr(sys, "argv", ["pipeline.py", str(tmp_path / "a.md"), "--no-ai", "--out", str(tmp_path)])
    pipeline.main()
    assert ai_breaker.summary(FAILED_USAGE) in capsys.readouterr().out


def test_a_call_waiting_to_retry_stops_once_another_call_opens_the_breaker(monkeypatch):
    """멈춘 뒤엔 기다리던 요청도 다시 보내지 않음(R4 #6)"""
    tries = []

    def urlopen(req, timeout):
        tries.append(1)
        raise http(503)

    def sleep(s):
        ai_breaker._open = True  # 기다리는 사이 다른 요청이 멈춤을 엶
    monkeypatch.setattr(ai_breaker.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ai_breaker.time, "sleep", sleep)
    with pytest.raises(ai_breaker.Unavailable):
        ai_breaker.call_with_retry("req")
    assert len(tries) == 1


def test_a_step_skipped_for_a_missing_key_is_counted_and_marked_for_redo(monkeypatch):
    """AI 를 켰는데 키가 없어 건너뛴 단계 — 끝 요약 · 품질 점검(--redo-problems)이 알게(R4 #10)"""
    import enrich
    import quality_meta
    ai.reset()
    monkeypatch.setattr(ai, "key_for", lambda role: (_ for _ in ()).throw(SystemExit("no key")))
    assert enrich.has_key("그림 설명 건너뜀", "그림") is None
    u = ai.usage()
    assert ai_breaker.without_ai(u) == {"그림": 1}
    meta = {"selection": {}, "ai_usage": u}
    got = quality_meta.fallback_check(meta)
    assert got["status"] == "경고" and "pictures AI 키 없음" in got["reasons"]
