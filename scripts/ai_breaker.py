"""AI 호출 실패 다루기 — 재시도 · 연속 실패 멈춤(서킷 브레이커) · 알림 (2026-12-14 · ai.py 가 부름)

- 재시도(call_with_retry): 429 · 5xx · 네트워크 끊김 · 시간 초과는 2 · 4 · 8초(retry-after 가 있으면 그만큼 · 상한 60초) + 흔들림 쉬고 모두 최대 4번(처음 + 다시 3번).
  이번 실행에서 처음 다시 시도할 때 한 줄 알림 — 조용히 몇 초씩 멈춘 것처럼 보이지 않게
- 실패 알림(guard): AI 요청이 끝내 실패하면 그때 바로 「그 부분은 AI 없이」 한 줄 — 끝까지 기다려야 알게 되지 않게
- 연속 실패 멈춤(guard): 서비스 실패(키 · 바쁨 · 서버 · 네트워크)가 한 실행에서 잇달아 LIMIT 번이면 열림 → 남은 AI 호출은 보내지 않고 바로 Unavailable
  (부른 쪽은 지금 실패와 같은 길 — 그 칸 · 쪽 · 그림을 AI 없이 · 읽기 점검 「AI 실패」 · batch --redo-problems 가 다시).
  성공하면 셈을 0 으로 · 내용 거름(400 · Blocked) 같은 그 요청만의 실패는 안 셈 · 캐시에 있는 답은 열려도 그대로 씀(ai.call 이 먼저 봄)
- 끝 요약(without_ai · summary): 문서 · 폴더를 다 돌린 뒤 「AI 없이 처리한 곳」 수
- `CHUNKING_LAB_AI_BREAKER`(기본 3 · 0 = 끔)
shortcut: 열리면 그 실행 끝까지 닫지 않음(잠깐 뒤 한 번 떠보기 없음) — 긴 batch 중 잠깐 끊긴 뒤 되살아나는 일이 잦으면 그때 시간을 두고 다시 열어 보기
"""
import http.client
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request

LIMIT = int(os.environ.get("CHUNKING_LAB_AI_BREAKER", "3"))
def busy(code: int) -> bool:
    """다시 보내 볼 만한 것 — 429(바쁨) · 5xx 서버 오류 전부(529 = Anthropic 바쁨 · 520 ~ 524 = 앞단 프록시) · R4 #7"""
    return code == 429 or 500 <= code < 600


def service(code: int) -> bool:
    """다음 요청도 똑같이 막힐 실패 — 키 · 권한(401 · 403) + busy"""
    return code in (401, 403) or busy(code)


ROLE_NAME = {"스캔": "스캔 페이지", "분류 디시젼": "분류"}  # 알림에 쓰는 이름(ai.ROLES 열쇠 → 사람 말)
_lock = threading.Lock()
_streak = 0
_open = False
_told_retry = False


class Unavailable(Exception):
    """연속 실패로 이번 실행의 AI 호출을 멈춤 — 보내지 않았으니 돈 · 시간 안 씀"""


def say(key: str, **values) -> None:
    from messages import t
    print(t(key, **values), file=sys.stderr, flush=True)


def why(e: Exception) -> str:
    return f"{type(e).__name__}: {str(e)[:80]}"


def is_service(e: Exception) -> bool:
    if isinstance(e, urllib.error.HTTPError):  # URLError 의 하위라 먼저
        return service(e.code)
    return isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.RemoteDisconnected))


def call_with_retry(req, open_=None, tries: int = 4) -> dict:
    """429 · 5xx · 네트워크 끊김 · 시간 초과는 기다렸다 다시(최대 tries 번) · 400 · 401 등은 바로 올림
    — 2026-11-25 3.6 Flash 503 으로 기록이 빈 적 있음 · 2026-11-28 네트워크 끊김도 더함(조각 D)"""
    global _told_retry
    for n in range(tries):
        wait = 2 ** (n + 1)
        try:
            with (open_ or urllib.request.urlopen)(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if not busy(e.code) or n == tries - 1:
                raise
            told = (e.headers or {}).get("retry-after", "")  # 서버가 정한 기다림(초) — 날짜 모양이면 무시(2026-11-30 S2)
            wait, err = (max(wait, float(told)) if told.replace(".", "", 1).isdigit() else wait), e
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.RemoteDisconnected) as e:
            if n == tries - 1:
                raise
            err = e
        if not _told_retry:
            _told_retry = True
            say("ai_retrying", why=why(err))
        time.sleep(min(wait, 60) + random.random())  # 흔들림 — 동시에 막힌 요청이 한꺼번에 다시 몰리지 않게 · 기다림 상한 60초
        if _open:  # 기다리는 사이 다른 요청이 멈춤을 열었으면 다시 보내지 않음(R4 #6)
            raise Unavailable("AI 연속 실패로 이번 실행은 AI 없이")


def guard(send, role: str):
    """send() 를 부르고 결과로 셈을 고친다 — 실패하면 바로 알림 · 열렸으면 부르지 않고 Unavailable"""
    global _streak, _open
    if _open:
        raise Unavailable("AI 연속 실패로 이번 실행은 AI 없이")
    try:
        got = send()
    except Exception as e:
        opened, n = False, 0
        if is_service(e):
            with _lock:
                _streak += 1
                opened, n = bool(LIMIT) and _streak >= LIMIT and not _open, _streak  # 연 그 순간의 수(잠금 밖에서 다시 읽으면 바뀔 수 있음)
                _open = _open or opened
        from messages import word
        say("ai_item_failed", what=word(ROLE_NAME.get(role, role)), why=why(e))
        if opened:
            say("ai_breaker_open", n=n)
        raise
    with _lock:
        _streak = 0
    return got


def without_ai(usage: dict) -> dict:
    """사용량(ai.usage · meta 의 ai_usage) → 자리마다 AI 없이 처리한 수(실패 + 멈춘 뒤 건너뜀 + 키가 없어 건너뛴 단계 1) — 없으면 빈 사전
    · 앱 답 기다림(waiting)은 안 셈 — 앱이 답하면 다시 돌릴 때 씀"""
    return {role: n for role, u in (usage or {}).items() if (n := sum(u.get(k) or 0 for k in ("failed", "skipped", "no_key")))}


def summary(usage: dict) -> str | None:
    """끝 줄 — 「AI 없이 처리한 곳 n곳 (그림 1 · 스캔 페이지 2)」 · 없으면 None"""
    from messages import t, word
    got = without_ai(usage)
    if not got:
        return None
    named = {}
    for r, n in got.items():  # 분류 · 분류 디시젼은 같은 「분류」로 합침
        named[ROLE_NAME.get(r, r)] = named.get(ROLE_NAME.get(r, r), 0) + n
    return t("ai_without_done", n=sum(got.values()), parts=" · ".join(f"{word(k)} {n}" for k, n in named.items()))


def reset() -> None:
    """시험 · 한 프로세스에서 새로 시작할 때"""
    global _streak, _open, _told_retry
    with _lock:
        _streak, _open, _told_retry = 0, False, False
