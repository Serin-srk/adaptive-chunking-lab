"""처음 고르기 · 설정 파일(사람마다 하나) — 언어(en | ko) · AI 방식(free | key | app — 키 없이 내 AI 앱 | url — OpenAI 형식 주소 · 모델 아무거나) · 임베딩(허깅페이스 이름 | 파일.py:함수 | none). 2026-12-13 공개판

다시 고르기:      uv run python scripts/settings.py
지금 설정 보기:   uv run python scripts/settings.py --show   (없으면 {} — AI 앱이 처음인지 볼 때)
묻지 않고 바꾸기: uv run python scripts/settings.py --lang en --ai url --ai-url http://localhost:11434/v1 --ai-model llava   (AI 앱이 말을 듣고 대신 돌릴 때)
이번 한 번만:     pipeline · batch 에 --ai / --no-ai · batch 에 --embed (저장된 설정은 그대로)
자리: ~/.config/chunking-lab/settings.json (CHUNKING_LAB_SETTINGS 로 바꿈) · 키 값은 여기 쓰지 않음(gemini_key.py)
처음 pipeline · batch 를 터미널에서 돌리면 한 번 물음 · 묻지 못하면(폴더 처리 · AI 앱 안) 무료로 돌리고 한 줄 안내
"""
import argparse
import ipaddress
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from messages import t

PATH = Path(os.environ.get("CHUNKING_LAB_SETTINGS", Path.home() / ".config" / "chunking-lab" / "settings.json"))
LANGS, MODES = ("en", "ko"), ("free", "key", "app", "url")
DEFAULT_EMBED = "BAAI/bge-m3"  # = pipeline.TOKENIZER(여기선 docling 을 안 읽으려고 글자로)


def load() -> dict:
    """저장된 설정 — 없으면 {} · 깨졌거나 모르는 값이면 멈춤(조용히 무료로 바꾸지 않음)"""
    if not PATH.exists():
        return {}
    try:
        s = json.loads(PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        s = None
    if not isinstance(s, dict) or s.get("lang") not in LANGS or s.get("ai") not in MODES or not str(s.get("embed", "x")).strip() or not url_ok(s):
        raise SystemExit(t("bad_file", path=PATH))
    return s


def address_ok(url) -> bool:
    """AI 주소 — https 는 어디든 · http(암호화 안 됨)는 이 컴퓨터 · 집 안 네트워크만 · 서버 이름이 있어야 · 주소 안 아이디 · 비밀번호(키)는 안 받음(설정 파일 · --show 에 남으므로)"""
    if not isinstance(url, str):
        return False
    try:
        u = urlsplit(url.strip())
        host = u.hostname or ""
        u.port  # 숫자가 아닌 포트면 ValueError
    except ValueError:
        return False
    try:
        local = host in ("localhost", "host.docker.internal") or host.endswith((".local", ".localhost")) or ipaddress.ip_address(host).is_private
    except ValueError:  # 이름(예: api.openai.com) — IP 가 아님
        local = False
    return bool(host) and u.username is None and u.password is None and (u.scheme == "https" or (u.scheme == "http" and local))


def url_ok(s: dict) -> bool:
    """url 모드면 쓸 수 있는 주소(address_ok) · 모델 이름이 있어야 함 — 고를 때 · 저장 · 다시 읽을 때 같은 검사"""
    model = s.get("ai_model")
    return s.get("ai") != "url" or (address_ok(s.get("ai_url")) and isinstance(model, str) and bool(model.strip()))


def save(s: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def bind_key(s: dict, here: bool = False) -> dict:
    """url 모드의 키(CHUNKING_LAB_AI_KEY · 키체인 chunking-lab-ai)는 처음 고른 주소에만 보냄 — 주소를 바꿔도 키가 따라가지 않게(R4 #1) · 옮기려면 --ai-key-here"""
    try:
        old = load().get("ai_key_for")
    except SystemExit:  # 깨진 옛 파일 — 새로 고르는 중이니 묶인 주소 없음으로
        old = None
    if s.get("ai") != "url":
        return s | ({"ai_key_for": old} if old else {})
    if here or not old:
        return s | {"ai_key_for": s["ai_url"]}
    if old != s["ai_url"]:
        print(t("key_stays", lang=s["lang"], old=old), file=sys.stderr)
    return s | {"ai_key_for": old}


def pick(question: str, n: int, ask) -> int:
    """1 ~ n 중 하나(빈칸 = 1) — 모르는 답이면 다시 물음"""
    while True:
        got = ask(question).strip() or "1"
        if got.isdigit() and 1 <= int(got) <= n:
            return int(got)


def text(question: str, need: str, ask) -> str:
    """빈칸이 아닌 글(need 가 있으면 그 글자를 담은 것)이 올 때까지 다시 물음"""
    while not (got := ask(question).strip()) or need not in got:
        pass
    return got


def ask_all(ask=input, say=print) -> dict:
    s = {"lang": LANGS[pick(t("q_lang"), 2, ask) - 1]}
    s["ai"] = MODES[pick(t("q_ai", lang=s["lang"]), 4, ask) - 1]
    if s["ai"] == "url":
        while not address_ok(got := ask(t("q_url", lang=s["lang"])).strip()):  # 같은 검사로 다시 물음
            say(t("bad_url", lang=s["lang"]))
        s["ai_url"] = got
        s["ai_model"] = text(t("q_model", lang=s["lang"]), "", ask)
    if s["ai"] != "free":
        say(t(f"{s['ai']}_hint", lang=s["lang"]))
    n = pick(t("q_embed", lang=s["lang"]), 4, ask)
    s["embed"] = {1: DEFAULT_EMBED, 4: "none"}.get(n) or text(t(f"q_embed_{n}", lang=s["lang"]), ":" if n == 3 else "", ask)
    if n == 3:
        say(t("func_hint", lang=s["lang"]))
    s = bind_key(s)
    save(s)
    say(t("saved", lang=s["lang"], path=PATH))
    return s


def current(interactive: bool | None = None) -> dict:
    """저장된 설정 → 없으면 터미널일 때 한 번 묻고 저장 → 못 물으면 {}(부른 쪽이 무료로)"""
    s = load()
    if s:
        return s
    if interactive is None:
        interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if not interactive:
        return {}
    try:
        return ask_all()
    except EOFError:  # 답 없이 입력이 끝남(Ctrl-D) — 저장하지 않고 이번엔 무료로(부른 쪽이 한 줄 안내)
        print()
        return {}


def main() -> None:
    ap = argparse.ArgumentParser(description=t("h_settings"))
    ap.add_argument("--lang", choices=LANGS)
    ap.add_argument("--ai", choices=MODES)
    ap.add_argument("--ai-url")
    ap.add_argument("--ai-model")
    ap.add_argument("--embed", help=t("embed"))
    ap.add_argument("--ai-key-here", action="store_true", help=t("h_key_here"))
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.show:
        print(json.dumps(load(), ensure_ascii=False))
        return
    if not (a.lang or a.ai or a.embed or a.ai_url or a.ai_model or a.ai_key_here):
        ask_all()
        return
    s = load() or {"lang": "en", "ai": "free"}
    s |= {k: v for k, v in (("lang", a.lang), ("ai", a.ai), ("embed", a.embed), ("ai_url", a.ai_url), ("ai_model", a.ai_model)) if v}
    if not url_ok(s):
        raise SystemExit(t("bad_url", lang=s["lang"]))
    s = bind_key(s, a.ai_key_here)
    save(s)
    print(t("saved", lang=s["lang"], path=PATH))


if __name__ == "__main__":
    main()
