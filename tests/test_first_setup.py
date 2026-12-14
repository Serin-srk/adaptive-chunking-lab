"""처음 고르기(언어 · AI 방식) · 설정 파일 · 중간에 바꾸기 · 이번 한 번만 덮어쓰기 · 두 언어 문장표 (2026-12-13 공개판)."""
import json
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

import ai
import messages
import settings

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def args(ai_flag=None):
    return Namespace(ai=ai_flag, scans=None, formulas=None, pictures=None, classify=None)


def test_first_run_asks_language_then_ai_and_saves_once(capsys):
    answers = iter(["2", "2", "1"])                              # 한국어 · 내 키로 · BGE-M3
    got = settings.ask_all(ask=lambda q: next(answers), say=print)
    assert got == {"lang": "ko", "ai": "key", "embed": "BAAI/bge-m3"} and json.loads(settings.PATH.read_text()) == got
    out = capsys.readouterr().out
    assert "ANTHROPIC_API_KEY" in out and "저장했습니다" in out    # 키 자리 안내 · 고른 언어로
    assert "sk-" not in settings.PATH.read_text()                 # 설정 파일에 키 값은 없음
    assert settings.current(interactive=True) == got              # 두 번째는 안 물음(물으면 next 가 StopIteration)


def test_unknown_answer_is_asked_again_and_empty_means_first_choice():
    answers = iter(["3", "abc", "", "9", "1", "5", ""])
    assert settings.ask_all(ask=lambda q: next(answers), say=lambda m: None) == {"lang": "en", "ai": "free", "embed": "BAAI/bge-m3"}


def test_no_terminal_and_no_settings_runs_free_with_one_line_notice(capsys):
    a = args()
    ai.choose(a)
    assert (a.ai, a.scans, a.pictures) == (False, "none", "none")
    assert a.ai_mode == {"ai": "free", "from": "default"}
    assert "AI 는 꺼져 있습니다" in capsys.readouterr().err
    assert not settings.PATH.exists()                             # 묻지 못했으면 아무것도 저장하지 않음



def test_input_ending_without_answer_runs_free_and_saves_nothing(monkeypatch):
    monkeypatch.setattr(settings, "ask_all", lambda: (_ for _ in ()).throw(EOFError()))
    assert settings.current(interactive=True) == {} and not settings.PATH.exists()

def test_saved_key_turns_ai_on_and_one_run_option_overrides_without_saving():
    settings.save({"lang": "en", "ai": "key"})
    a = args()
    ai.choose(a)
    assert (a.scans, a.formulas, a.pictures, a.classify) == ("claude", "claude", "claude", "vote")
    assert a.ai_mode == {"ai": "key", "from": "settings"}
    a = args(False)                                               # --no-ai
    ai.choose(a)
    assert a.scans == "none" and a.ai_mode == {"ai": "free", "from": "option"}
    assert json.loads(settings.PATH.read_text())["ai"] == "key"   # 저장된 설정은 그대로


def test_broken_or_unknown_settings_stop_instead_of_silently_changing_mode():
    settings.PATH.parent.mkdir(parents=True, exist_ok=True)
    for bad in ("{not json", json.dumps({"lang": "fr", "ai": "free"}), json.dumps({"lang": "en", "ai": "all"}), "[]"):
        settings.PATH.write_text(bad)
        with pytest.raises(SystemExit, match="settings.py"):
            ai.choose(args())


def test_change_mid_way_by_command_without_questions(tmp_path):
    path = tmp_path / "s.json"
    run = lambda *opt: subprocess.run([sys.executable, "settings.py", *opt], cwd=SCRIPTS, capture_output=True, text=True,  # noqa: E731
                                      env={"CHUNKING_LAB_SETTINGS": str(path), "PATH": "/usr/bin:/bin"}, check=True, stdin=subprocess.DEVNULL)
    run("--ai", "key")
    assert json.loads(path.read_text()) == {"lang": "en", "ai": "key"}
    out = run("--lang", "ko").stdout                              # 말로 「한국어로」 → AI 앱이 이 명령을 돌림
    assert json.loads(path.read_text()) == {"lang": "ko", "ai": "key"} and "저장했습니다" in out


def test_every_message_has_both_languages_and_follows_the_saved_language(monkeypatch):
    assert all(len(pair) == 2 and all(pair) and pair[0] != pair[1] or k == "q_lang" for k, pair in messages.MESSAGES.items())
    settings.save({"lang": "en", "ai": "free"})
    assert messages.t("d_pipeline") == "One document → chunk file"
    settings.save({"lang": "ko", "ai": "free"})
    assert messages.t("d_pipeline") == "문서 하나 → 청크 파일"
    settings.PATH.unlink()
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    assert messages.t("notice_free").startswith("AI is off")     # 설정이 없으면 컴퓨터 언어
    assert "{" in messages.t("where")                             # 예시 JSON 의 { } 를 그대로 둠


def test_record_words_shown_in_english_but_kept_in_korean_for_korean():
    from messages import word
    assert word("검증 완료 기본값", "en") == "verified default" and word("검증 완료 기본값", "ko") == "검증 완료 기본값"
    assert word("스캔 3쪽 OCR", "en") == "OCR of scanned page 3"
    assert word("모르는 까닭 → fixed@256", "en") == "모르는 까닭 → fixed@256"   # 모르는 낱말은 그대로
