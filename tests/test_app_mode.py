"""키 없이 내 AI 앱 모드(app) — 할 일 폴더에 그림 · 질문을 남기고, AI 앱이 적은 답을 다음 실행에 씀 (2026-12-13 공개판 · 진짜 AI 안 부름)."""
import json
import os
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

import ai
import settings

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def args(ai_flag=None, classify=None):
    return Namespace(ai=ai_flag, scans=None, formulas=None, pictures=None, classify=classify)


def test_saved_app_turns_picture_steps_on_without_a_key_and_keeps_classify_free(monkeypatch):
    settings.save({"lang": "en", "ai": "app"})
    a = args()
    ai.choose(a)
    assert (a.scans, a.formulas, a.pictures, a.classify) == ("claude", "claude", "claude", "rules")
    assert a.ai_mode == {"ai": "app", "from": "settings"} and ai.app_on()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert ai.key_for("그림") == "app" and ai.label("그림") == "app"      # 키를 찾지 않음
    a = args(True)                                                        # --ai 는 저장된 app 그대로
    ai.choose(a)
    assert a.ai_mode == {"ai": "app", "from": "option"}
    a = args(False)                                                       # --no-ai
    ai.choose(a)
    assert a.ai_mode["ai"] == "free" and not ai.app_on() and a.pictures == "none"
    settings.save({"lang": "en", "ai": "free"})
    a = args(True)                                                        # 저장이 free 면 --ai 는 key
    ai.choose(a)
    assert a.ai_mode["ai"] == "key" and not ai.app_on()


def test_no_answer_leaves_a_task_then_the_written_answer_is_used_and_cached(monkeypatch, tmp_path):
    monkeypatch.setenv("CHUNKING_LAB_AI_APP", "1")
    monkeypatch.setattr(ai, "CACHE", str(tmp_path / "cache"))
    with pytest.raises(ai.Waiting):
        ai.call("그림", b"PNG", "Describe this image.", "app")
    task = json.loads(next(Path(ai.APP_TASKS).glob("*.json")).read_text())
    folder = Path(ai.APP_TASKS)
    assert task["role"] == "그림" and task["question"] == "Describe this image." and (folder / task["image"]).read_bytes() == b"PNG"
    assert ai.app_pending() == 1 and ai.usage()["그림"]["waiting"] == 1 and ai.usage()["그림"]["failed"] == 0
    (folder / task["write_answer_to"]).write_text("A red bar chart.\n")
    assert ai.call("그림", b"PNG", "Describe this image.", "app")["text"] == "A red bar chart."
    assert ai.app_pending() == 0 and not list(folder.iterdir())             # 쓴 할 일은 치움(답은 캐시에)
    assert ai.call("그림", b"PNG", "Describe this image.", "app")["text"] == "A red bar chart."
    assert ai.usage()["그림"]["cached"] == 1 and ai.usage()["그림"]["usd"] is None


def test_empty_answer_means_skip_and_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setenv("CHUNKING_LAB_AI_APP", "1")
    monkeypatch.setattr(ai, "CACHE", str(tmp_path / "cache"))
    with pytest.raises(ai.Waiting):
        ai.call("스캔", b"P", "q", "app")
    (Path(ai.APP_TASKS) / json.loads(next(Path(ai.APP_TASKS).glob("*.json")).read_text())["write_answer_to"]).write_text("  \n")
    with pytest.raises(ai.Blocked):
        ai.call("스캔", b"P", "q", "app")
    with pytest.raises(ai.Waiting):                                         # 캐시 안 됨 → 다음 실행에 다시 물음
        ai.call("스캔", b"P", "q", "app")


def test_company_only_vote_is_not_sent_to_the_app(monkeypatch):
    monkeypatch.setenv("CHUNKING_LAB_AI_APP", "1")
    with pytest.raises(ai.Blocked):
        ai.call("분류 디시젼", b"", "{}", "app")
    assert not Path(ai.APP_TASKS).exists()


def test_first_run_offers_the_app_mode_with_its_hint(capsys):
    answers = iter(["1", "3", "4"])
    assert settings.ask_all(ask=lambda q: next(answers), say=print) == {"lang": "en", "ai": "app", "embed": "none"}
    assert "No key needed" in capsys.readouterr().out


def test_show_prints_the_saved_setting_for_an_ai_app(tmp_path):
    path = tmp_path / "s.json"
    run = lambda *opt: subprocess.run([sys.executable, "settings.py", *opt], cwd=SCRIPTS, capture_output=True, text=True, check=True,  # noqa: E731
                                      env={"CHUNKING_LAB_SETTINGS": str(path), "PATH": os.environ["PATH"]}).stdout
    assert run("--show").strip() == "{}"
    run("--ai", "app", "--lang", "ko")
    assert json.loads(run("--show")) == {"lang": "ko", "ai": "app"}


def test_tasks_not_asked_again_this_run_are_cleared_and_not_counted(tmp_path):
    """입력에서 뺀 문서의 옛 질문이 남아 앱이 읽지 않게 — 이번 실행에서 다시 묻지 않은 할 일은 끝에 치움(R4 #9)"""
    import os
    import time
    ai.scope_tasks(tmp_path / "folder")
    for q in ("old", "new"):
        with pytest.raises(ai.Waiting):
            ai.app_answer("그림", b"png", q)
    old = next(p for p in ai.tasks_dir().glob("*.json") if json.loads(p.read_text())["question"] == "old")
    os.utime(old, (time.time() - 3600, time.time() - 3600))   # 지난 실행에서 물은 것
    assert ai.app_pending() == 1 and not old.exists() and not old.with_suffix(".png").exists()


def test_waiting_for_the_app_is_not_counted_as_an_ai_failure(monkeypatch):
    """앱 답을 기다리는 칸 · 그림 · 수식은 「AI 실패」가 아니라 「기다림」(R4 #13) — 읽기 점검 경고 · 품질 Fallback 에 안 잡힘"""
    from types import SimpleNamespace

    import picture_read
    import quality_meta
    import read_check

    def ask(image, prompt):
        raise ai.Waiting("t")
    monkeypatch.setattr(picture_read, "describe_upright", lambda img, ask_, q: ask(img, q))
    pic = SimpleNamespace(self_ref="#/pictures/0", caption_text=lambda doc: "")
    got = picture_read.apply(None, [(pic, None)], ask, "en")
    assert got["실패"] == 0 and got["기다림"] == 1
    meta = {"pictures": got, "scans": {"기다림": 2}, "formulas": {"실패": 0, "기다림": 1}, "selection": {}}
    run = {"meta": meta, "elements": [{"label": "title", "text": "x", "ref": "#/texts/0"}]}
    assert not any("AI" in w for w in read_check.check(run))
    assert quality_meta.fallback_check(meta)["reasons"] == []
