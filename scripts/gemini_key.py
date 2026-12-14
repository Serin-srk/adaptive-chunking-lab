"""API 키 읽기(Gemini · Claude · 내 AI 주소) — 키는 맥 키체인에만 두고 저장소·로그·화면에 남기지 않는다.

넣기(사용자가 터미널에서 한 번, 입력은 화면에 안 보임):
  Gemini  security add-generic-password -U -a "$USER" -s chunking-lab-gemini -w
  Claude  security add-generic-password -U -a "$USER" -s chunking-lab-anthropic -w
  내 AI 주소(url 모드 · 없어도 됨)  security add-generic-password -U -a "$USER" -s chunking-lab-ai -w
확인: uv run python scripts/gemini_key.py   (키 값은 출력하지 않음)
지우기: security delete-generic-password -s <항목 이름>

읽는 순서: 환경변수(GEMINI_API_KEY · ANTHROPIC_API_KEY · CHUNKING_LAB_AI_KEY) → 키체인 항목
"""
import os
import subprocess
import sys

from messages import t

SERVICE = "chunking-lab-gemini"
CLAUDE_SERVICE = "chunking-lab-anthropic"


def read_key(env: str, service: str) -> str:
    if key := os.environ.get(env, "").strip():
        return key
    try:  # 키체인(security)은 맥에만 — 윈도우는 환경변수로
        r = subprocess.run(["security", "find-generic-password", "-s", service, "-w"], capture_output=True, text=True)
    except FileNotFoundError:
        r = None
    if r and r.returncode == 0 and (key := r.stdout.strip()):
        return key
    raise SystemExit(t("no_key", env=env, service=service))


def gemini_key() -> str:
    return read_key("GEMINI_API_KEY", SERVICE)


def claude_key() -> str:
    return read_key("ANTHROPIC_API_KEY", CLAUDE_SERVICE)


_told = set()


def url_key(address: str, bound: str) -> str:
    """내 AI 주소의 키 — 로컬 서버(Ollama 등)는 키가 없으므로 없으면 빈 글 · 키가 다른 주소에 묶였으면 보내지 않고 한 번 알림(R4 #1)"""
    try:
        key = read_key("CHUNKING_LAB_AI_KEY", "chunking-lab-ai")
    except SystemExit:
        return ""
    if address == bound:
        return key
    if address not in _told:
        _told.add(address)
        print(t("key_not_sent", old=bound or "-"), file=sys.stderr)
    return ""


if __name__ == "__main__":
    for name, env, fn in (("Gemini", "GEMINI_API_KEY", gemini_key), ("Claude", "ANTHROPIC_API_KEY", claude_key)):
        try:
            print(t("key_found", name=name, where=t("key_env" if os.environ.get(env, "").strip() else "key_chain"), n=len(fn())))
        except SystemExit as e:
            print(f"{name}: {e}")
