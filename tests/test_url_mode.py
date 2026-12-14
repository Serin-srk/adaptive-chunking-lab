"""내 AI 주소 모드(url) — OpenAI 형식(chat/completions) 주소 · 모델 · 키 하나로 아무 AI 나 (2026-12-13 공개판 · 진짜 AI 안 부름 · 가짜 서버)"""
import base64
import json
import os
import sys
import threading
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import ai
import settings


@pytest.fixture
def server():
    """받은 요청을 seen 에 남기고 answer[0] 을 돌려주는 가짜 OpenAI 형식 서버"""
    seen, answer = [], [None]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
            data = json.dumps(answer[0]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/v1", seen, answer
    httpd.shutdown()


def reply(text, finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}], "usage": {"prompt_tokens": 12, "completion_tokens": 5}}


def args(ai_flag=None):
    return Namespace(ai=ai_flag, scans=None, formulas=None, pictures=None, classify=None)


def test_setup_asks_address_and_model_and_turns_picture_steps_on():
    answers = iter(["1", "4", "localhost:11434", "http://localhost:11434/v1", "llava", "4"])  # 주소는 http 로 시작할 때까지 다시 물음
    s = settings.ask_all(ask=lambda q: next(answers), say=lambda *_: None)
    assert s == {"lang": "en", "ai": "url", "ai_url": "http://localhost:11434/v1", "ai_model": "llava", "embed": "none",
                 "ai_key_for": "http://localhost:11434/v1"}  # 키는 처음 고른 주소에 묶임
    a = args()
    ai.choose(a)
    assert (a.scans, a.formulas, a.pictures, a.classify) == ("claude", "claude", "claude", "rules")  # 분류 투표는 회사 API 셋이라 규칙
    assert a.ai_mode == {"ai": "url", "from": "settings"} and ai.url_on() and not ai.app_on()
    assert ai.label("그림") == "llava" and ai.key_for("그림")  # 키가 없어도 단계를 건너뛰지 않음(로컬 서버는 키 없음)
    a = args(True)  # --ai 는 저장된 url 그대로
    ai.choose(a)
    assert a.ai_mode == {"ai": "url", "from": "option"} and ai.url_on()
    a = args(False)  # --no-ai
    ai.choose(a)
    assert a.ai_mode["ai"] == "free" and not ai.url_on() and a.pictures == "none"


def test_picture_and_question_go_to_the_address_in_openai_form(server, monkeypatch):
    url, seen, answer = server
    settings.save({"lang": "en", "ai": "url", "ai_url": url, "ai_model": "llava", "embed": "none", "ai_key_for": url})
    ai.choose(args())
    answer[0] = reply("  A red bar chart.  ")
    monkeypatch.setenv("CHUNKING_LAB_AI_KEY", "")
    monkeypatch.setattr("gemini_key.read_key", lambda env, service: os.environ.get(env) or (_ for _ in ()).throw(SystemExit("no key")))  # 키체인 없음
    assert ai.call("그림", b"PNG", "Describe this image.", ai.key_for("그림"))["text"] == "A red bar chart."
    got = seen[-1]
    assert got["path"] == "/v1/chat/completions" and got["auth"] is None  # 키가 없으면 머리글도 없음
    assert got["body"]["model"] == "llava"
    text, image = got["body"]["messages"][0]["content"]
    assert text == {"type": "text", "text": "Describe this image."}
    assert image["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(b"PNG").decode()
    assert ai.usage()["그림"] | {} == {"model": "llava", "calls": 1, "cached": 0, "failed": 0, "waiting": 0,
                                      "in_tokens": 12, "out_tokens": 5, "usd": None}  # 값 모르는 모델은 비용 None
    monkeypatch.setenv("CHUNKING_LAB_AI_KEY", "sk-test")
    ai.call("그림", b"PNG2", "Describe this image.", ai.key_for("그림"))
    assert seen[-1]["auth"] == "Bearer sk-test"


def test_filtered_or_empty_answer_keeps_the_item_without_ai(server):
    url, _, answer = server
    settings.save({"lang": "en", "ai": "url", "ai_url": url, "ai_model": "m", "embed": "none"})
    ai.choose(args())
    for bad in (reply("", "stop"), reply("text", "content_filter"), reply(None)):
        answer[0] = bad
        with pytest.raises(ai.Blocked):
            ai.call("스캔", b"P", "q", "-")
    answer[0] = reply('{"ok": 1}')  # 서버는 답할 수 있어도
    with pytest.raises(ai.Blocked):  # 회사 API(분류 디시젼)는 주소로 안 보냄
        ai.call("분류 디시젼", b"", "{}", "-")


def test_settings_need_an_http_address_and_a_model(monkeypatch, capsys):
    settings.save({"lang": "en", "ai": "url", "embed": "none"})
    with pytest.raises(SystemExit):
        settings.load()
    settings.PATH.unlink()
    monkeypatch.setattr(sys, "argv", ["settings.py", "--ai", "url", "--ai-url", "http://localhost:1234/v1", "--ai-model", "qwen"])
    settings.main()
    assert settings.load() | {} == {"lang": "en", "ai": "url", "ai_url": "http://localhost:1234/v1", "ai_model": "qwen",
                                    "ai_key_for": "http://localhost:1234/v1"}
    monkeypatch.setattr(sys, "argv", ["settings.py", "--ai-url", "ftp://x"])
    with pytest.raises(SystemExit):
        settings.main()


def test_saved_key_goes_only_to_the_address_it_was_first_set_for(server, monkeypatch, capsys):
    """키를 등록해 쓰다가 주소를 바꾸면 키는 새 주소로 가지 않음 — 옮기려면 --ai-key-here(R4 #1)"""
    url, seen, answer = server
    answer[0] = reply("ok")
    monkeypatch.setenv("CHUNKING_LAB_AI_KEY", "sk-test")
    for argv in (["--ai", "url", "--ai-url", url, "--ai-model", "m"], ["--ai-url", url + "/"]):  # 처음 고른 주소에 묶임 → 다른 주소로 바꿈
        monkeypatch.setattr(sys, "argv", ["settings.py", *argv])
        settings.main()
    assert settings.load()["ai_key_for"] == url and "--ai-key-here" in capsys.readouterr().err
    ai.choose(args())
    ai.call("그림", b"P1", "q", ai.key_for("그림"))
    assert seen[-1]["auth"] is None                                   # 새 주소엔 키를 안 보냄
    monkeypatch.setattr(sys, "argv", ["settings.py", "--ai-key-here"])
    settings.main()
    ai.choose(args())
    ai.call("그림", b"P2", "q", ai.key_for("그림"))
    assert seen[-1]["auth"] == "Bearer sk-test"                       # 사람이 옮겼을 때만
