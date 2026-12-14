import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


@pytest.fixture(autouse=True)
def no_ai_cache(monkeypatch):
    """시험은 가짜 AI 답을 쓰므로 사용자 캐시(~/.cache/chunking-lab/ai)를 읽거나 쓰지 않게 — 사용량 기록도 시험마다 비움"""
    import ai
    import convert_cache
    monkeypatch.setattr(ai, "CACHE", "off")
    monkeypatch.setattr(convert_cache, "CACHE", "off")  # Docling 변환 캐시도 — 시험마다 새로 변환(캐시 시험은 tmp 폴더를 따로 줌)
    monkeypatch.setenv("CHUNKING_LAB_AI_CACHE", "off")      # 일꾼 프로세스(문서 병렬 시험)도 물려받게
    monkeypatch.setenv("CHUNKING_LAB_DOCLING_CACHE", "off")
    ai.reset()
    import ai_breaker
    ai_breaker.reset()  # 연속 실패 멈춤은 실행(프로세스) 전체 상태 — 앞 시험의 실패가 다음 시험의 AI 를 막지 않게



@pytest.fixture(autouse=True)
def no_user_settings(monkeypatch, tmp_path, request):
    """시험은 사용자 설정 파일(~/.config/chunking-lab/settings.json)을 읽거나 쓰지 않고 · 안내 문장은 한국어로(시험이 한국어 문장을 봄)"""
    import settings
    monkeypatch.setattr(settings, "PATH", tmp_path / "no-settings" / "settings.json")
    monkeypatch.setenv("CHUNKING_LAB_SETTINGS", str(tmp_path / "no-settings" / "settings.json"))
    monkeypatch.setenv("LANG", "ko_KR.UTF-8")
    monkeypatch.setenv("CHUNKING_LAB_AI_APP", "")                    # ai.choose 가 app 모드로 바꿔도 시험마다 되돌림
    monkeypatch.setenv("CHUNKING_LAB_AI_URL", "")                    # url 모드도
    monkeypatch.setenv("CHUNKING_LAB_AI_MODEL", "")
    monkeypatch.setenv("CHUNKING_LAB_APP_SCOPE", "")                  # 명령마다 따로 두는 할 일 폴더도
    monkeypatch.setenv("CHUNKING_LAB_APP_SINCE", "")                  # 이번 실행 시작 시각(옛 할 일 치우기)도
    monkeypatch.setenv("CHUNKING_LAB_AI_KEY_FOR", "")                 # 키를 보내도 되는 주소도(R4 #1)
    for real in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):             # 회사 키 환경 변수도 — 키가 필요한 시험은 스스로 가짜 키를 넣음
        monkeypatch.delenv(real, raising=False)
    monkeypatch.setenv("CHUNKING_LAB_AI_KEY", "")                    # 이 컴퓨터의 진짜 키가 시험에 끼지 않게 — 키는 환경 변수만(키체인 안 봄)
    import gemini_key
    if request.module.__name__ != "test_gemini_key":  # 키 읽기 시험은 키체인 부르기를 스스로 가짜로 바꿈
        monkeypatch.setattr(gemini_key, "read_key", lambda env, service: os.environ.get(env, "").strip() or (_ for _ in ()).throw(SystemExit(f"no key {env}")))
    import ai
    monkeypatch.setattr(ai, "APP_TASKS", str(tmp_path / "app-tasks"))

@pytest.fixture(autouse=True)
def no_layout_vote_ai(monkeypatch):
    """파이프라인 기본은 생김새 투표(유료 AI 둘) — 시험은 진짜 AI 를 부르지 않게(키가 없는 것처럼 · 투표 시험은 따로 가짜를 넣음)"""
    import layout_vote
    monkeypatch.setattr(layout_vote, "ask_both", lambda doc, path: (None, None, ["시험 — AI 안 부름", "시험 — AI 안 부름"]))
