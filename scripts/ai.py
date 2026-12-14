"""AI 모델 연결부 — 파이프라인이 AI 를 부르는 자리(스캔 · 수식 · 그림)마다 회사 · 모델 · effort · 출력 상한을 이 표 한 곳에 둔다.
모델을 바꿀 때는 내부 기록 에 까닭(시험 기록 내부 기록)을 적고 ROLES 한 줄만 고친다.

회사: claude(picture_claude.describe — 표준 라이브러리 HTTP) · gemini(gemini_describe — 이 파일) · url(ask_url — OpenAI 형식 주소 하나로 아무 AI · 2026-12-13 공개판 · 모든 자리가 설정의 모델 하나). 키는 gemini_key.py 하나로만 읽는다.
받아 적기를 막으면(Claude 400 내용 거름 · Gemini RECITATION 등) 예외 — 부른 쪽이 그 칸 · 쪽은 OCR 글 그대로 둔다(지금과 같음). 계획: 내부 기록 · 실험 스크립트(picture_test · qa_crosscheck …)는 지난 시험 기록이라 이 표를 안 씀
- 동시 수: `CHUNKING_LAB_AI_WORKERS`(기본 4 · 스캔 쪽 · 수식 · 그림이 같이 씀) · 결과 순서는 그대로(ThreadPoolExecutor.map) · 사용량 · 비용: 자리마다 부른 수 · 캐시 · 실패 · 입출력 토큰 · 추정 비용(USAGE → pipeline meta 의 ai_usage)
- 재시도: 429 · 5xx · 네트워크 끊김은 2 · 4 · 8초(retry-after 가 있으면 그만큼 · 상한 60초) + 흔들림 쉬고 모두 최대 4번(처음 + 다시 3번 · call_with_retry — ai_breaker · 처음 다시 시도할 때 · 끝내 실패할 때 바로 알림) — 그래도 안 되면 예외(부른 쪽이 OCR · Docling 글로)
- 캐시: 같은 모델 · effort · 상한 · 질문 · 그림이면 저장한 답을 씀(돈 안 듦) — 실패한 호출은 저장 안 하므로 다시 돌리면 실패한 칸 · 쪽 · 그림만 새로 부름. 자리 `CHUNKING_LAB_AI_CACHE`(기본 ~/.cache/chunking-lab/ai · 저장소 밖) · `off` 면 안 씀 · 키는 저장 안 함
- 연속 실패 멈춤: 서비스 실패(키 · 바쁨 · 서버 · 네트워크)가 잇달아 3번이면 이번 실행의 남은 호출은 보내지 않음(ai_breaker · 사용량 skipped)
"""
import base64
import hashlib
import io
import json
import os
import sys
import threading
import urllib.request
from pathlib import Path

import ai_breaker  # noqa: E402 — 엔진 안 모듈(재시도 · 연속 실패 멈춤 · 알림)
from ai_breaker import call_with_retry  # noqa: E402,F401 — picture_claude · 시험이 ai 에서 부름

# 회사 · 모델 · effort · 출력 상한(생각 토큰 포함) — 근거: 스캔 T10~T12 · T45 / 수식 T32 / 그림 T34 (내부 기록)
ROLES = {
    "스캔": {"회사": "claude", "모델": "claude-haiku-5-5", "effort": "high", "상한": 16000},
    "수식": {"회사": "claude", "모델": "claude-haiku-5-5", "effort": "medium", "상한": 4096},
    "그림": {"회사": "claude", "모델": "claude-haiku-5-5", "effort": "high", "상한": 2048},
    "검증": {"회사": "claude", "모델": "claude-haiku-5-5", "effort": "low", "상한": 1024},  # 시험지 정답 독립 검증(발췌만 보고 답 · 같은 말 판정 — 2026-11-30 · 내부 기록)
    # 문서 생김새 셋 중 둘 투표(layout_vote · 2026-12-02 · 내부 기록 「6차」) — 잰 설정 그대로
    "분류": {"회사": "claude", "모델": "claude-haiku-5-5", "effort": "medium", "상한": 2048},
    "분류 디시젼": {"회사": "gemini-decision", "모델": "gemini-decision-1", "effort": "-", "상한": 0},
}
# 공개판 모드(decisions 2026-12-12 · 12-13) — free(AI 끔) · key(내 키로 회사 API · 유료) · app(키 없이 — Claude Code · Codex 같은 AI 앱이 할 일 폴더의 그림을 보고 답을 적음) · url(OpenAI 형식 주소 · 모델 — OpenAI · Ollama · LM Studio …) · 따로 준 옵션이 이김
SWITCH = {"scans": ("none", "claude"), "formulas": ("docling", "claude"), "pictures": ("none", "claude"), "classify": ("rules", "vote")}


def choose(a) -> None:
    """argparse 결과에서 안 준(None) AI 옵션을 채움 — --ai / --no-ai 가 있으면 그것 · 없으면 저장된 설정(settings.py · 처음이면 한 번 물음 · 못 물으면 무료 + 한 줄 안내)
    --ai 는 저장된 방식이 app · url 이면 그것 · 아니면 key · a.ai_mode = {"ai": free | key | app | url, "from": option | settings | default} — meta 에 남김"""
    import settings
    if a.ai is None:
        from messages import t
        saved = settings.current()
        mode, how = saved.get("ai", "free"), "settings" if saved else "default"
        if not saved:
            print(t("notice_free"), file=sys.stderr)
    else:
        saved = settings.load().get("ai")
        mode, how = (saved if saved in ("app", "url") else "key") if a.ai else "free", "option"
    a.ai, a.ai_mode = mode != "free", {"ai": mode, "from": how}
    url = settings.load() if mode == "url" else {}
    os.environ["CHUNKING_LAB_AI_APP"] = "1" if mode == "app" else ""  # ai.call 이 봄 · 문서 병렬 일꾼 프로세스도 물려받음
    os.environ["CHUNKING_LAB_AI_URL"], os.environ["CHUNKING_LAB_AI_MODEL"] = url.get("ai_url", ""), url.get("ai_model", "")
    os.environ["CHUNKING_LAB_AI_KEY_FOR"] = url.get("ai_key_for", "")  # 키를 보내도 되는 주소(settings.bind_key)
    for k, (off, on) in SWITCH.items():
        if getattr(a, k) is None:
            setattr(a, k, off if mode in ("app", "url") and k == "classify" else on if a.ai else off)  # 분류 투표는 회사 API 셋(디시젼)이라 app · url 에선 규칙


PROMPT = "Describe this image in a few sentences."  # Docling 그림 설명 기본 프롬프트(2.152.0) — 첫 시험과 같게 유지
# Gemini 는 생각 토큰도 상한에 들어가므로 생각을 가장 낮게(minimal — ai.google.dev/gemini-api/docs/thinking 2026-11-25) · 200 = 옛 그림 시험 출력 상한
GEMINI_CONFIG = {"maxOutputTokens": 200, "temperature": 0, "thinkingConfig": {"thinkingLevel": "minimal"}}
DECISION_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
GEMINI_BLOCKED = {"RECITATION", "SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"}
# USD / 1M 토큰(입력, 출력 — 생각 토큰은 출력으로 청구) · 근거: claude-api 스킬 모델 표(캐시 2026-11-03) · Haiku 5.5 는 프롬프트 100K 이하 값.
# 값을 모르는 모델(Gemini 등)은 비용 None — 토큰만 남김(값을 지어내지 않음)
PRICES = {"claude-haiku-5-5": (0.10, 0.50),
          "gemini-decision-1": (0.10, 0.0)}  # 입력만 청구 · aistudio.google.com/docs/decisions-api(T13 에서 확인 · classify_test.PRICE_PER_M)
USAGE: dict[str, dict] = {}
WORKERS = int(os.environ.get("CHUNKING_LAB_AI_WORKERS", "4"))  # 한 프로세스에서 동시에 보내는 AI 요청 수(스캔 쪽 · 수식 · 그림 같이) — 문서 병렬이면 × 문서 수
LOCK = threading.Lock()  # 동시 호출에서 사용량 숫자가 어긋나지 않게
CACHE = os.environ.get("CHUNKING_LAB_AI_CACHE", str(Path.home() / ".cache" / "chunking-lab" / "ai"))


NO_KEY = "-"  # url 모드에서 키 없이 부를 때(로컬 서버)
APP_TASKS = os.environ.get("CHUNKING_LAB_APP_TASKS", str(Path.home() / ".cache" / "chunking-lab" / "app-tasks"))  # ai_app 이 부를 때 읽음(시험이 바꿈)
from ai_app import Waiting, app_answer, app_on, app_pending, scope_tasks, tasks_dir  # noqa: E402,F401 — app 모드(키 없이 AI 앱) · 옛 이름 ai.* 그대로


def url_on() -> bool:
    return bool(os.environ.get("CHUNKING_LAB_AI_URL"))


class Blocked(Exception):
    """회사가 답을 막음(거절 · 빈 답 포함) — 그 칸 · 쪽 · 그림은 AI 없이(OCR · Docling 글 그대로) · 캐시 안 함"""


class Truncated(ValueError):
    """답이 출력 상한에서 잘림 — ValueError 라 스캔은 칸을 반씩 나눠 다시 묻고, 다른 자리는 AI 없이 · 캐시 안 함(R4 #2)"""


def label(role: str) -> str:
    """meta 의 「모델」 칸 — 옛 결과와 같은 모양(예: claude-haiku-5-5 high)"""
    r = ROLES[role]
    return "app" if app_on() else os.environ["CHUNKING_LAB_AI_MODEL"] if url_on() else f"{r['모델']} {r['effort']}"


def key_for(role: str) -> str:
    """그 자리 회사의 키 — 없으면 SystemExit(부른 쪽이 그 단계를 건너뜀)"""
    from gemini_key import claude_key, gemini_key
    if app_on():
        return "app"  # 키 없음 — AI 앱이 답을 적음
    if url_on():
        from gemini_key import url_key
        return url_key(os.environ["CHUNKING_LAB_AI_URL"], os.environ.get("CHUNKING_LAB_AI_KEY_FOR", "")) or NO_KEY  # 키 없음(로컬 서버) · 다른 주소의 키 — 표시 글
    return claude_key() if ROLES[role]["회사"] == "claude" else gemini_key()


def reset() -> None:
    USAGE.clear()


def no_key(role: str) -> None:
    """AI 를 켰는데 키가 없어 그 단계를 건너뜀 — 끝 요약 · 화면 · 품질 점검(→ --redo-problems)이 알게(R4 #10)"""
    with LOCK:
        u = USAGE.setdefault(role, {"model": ROLES[role]["모델"], "calls": 0, "cached": 0, "failed": 0, "waiting": 0, "in_tokens": 0, "out_tokens": 0})
        u["no_key"] = 1


def usage() -> dict:
    """자리마다 {model, calls, cached, failed, in_tokens, out_tokens, usd} — 값을 모르는 모델은 usd None"""
    out = {}
    for role, u in USAGE.items():
        price = PRICES.get(u["model"])
        out[role] = u | {"usd": round((u["in_tokens"] * price[0] + u["out_tokens"] * price[1]) / 1e6, 6) if price else None}
    return out


def from_cache(saved: Path | None) -> dict | None:
    """저장된 답 — 다른 실행의 캐시 정리가 막 지웠으면 없음으로 · 수정 시각 = 마지막 사용(cache_trim 이 오래 안 쓴 것부터 지움)"""
    try:
        hit = json.loads(saved.read_text(encoding="utf-8")) if saved else None
        if saved:
            saved.touch()
    except FileNotFoundError:
        return None
    return hit


def call(role: str, png: bytes, prompt: str, key: str) -> dict:
    """그림 + 질문 → {text, stop, in_tokens, out_tokens} · 캐시 · 사용량 기록. 실패는 세고 그대로 올림"""
    r = ROLES[role]
    if (app_on() or url_on()) and r["회사"] == "gemini-decision":
        raise Blocked("app · url 모드에서는 분류 디시젼(회사 API)을 안 씀")
    if app_on():
        r = {"회사": "app", "모델": "app", "effort": "-", "상한": 0}
    elif url_on():
        r = {"회사": "url", "모델": os.environ["CHUNKING_LAB_AI_MODEL"], "effort": "-", "상한": 0, "주소": os.environ["CHUNKING_LAB_AI_URL"]}
    with LOCK:
        u = USAGE.setdefault(role, {"model": r["모델"], "calls": 0, "cached": 0, "failed": 0, "waiting": 0, "in_tokens": 0, "out_tokens": 0})
    same = [r["회사"], r["모델"], r["effort"], r["상한"], prompt] + ([r["주소"]] if "주소" in r else [])  # 옛 캐시 이름은 그대로
    digest = hashlib.sha256(json.dumps(same).encode() + png).hexdigest()
    saved = Path(CACHE) / role / f"{digest}.json" if CACHE != "off" else None
    if (hit := from_cache(saved)) is not None:
        with LOCK:
            u["cached"] += 1
        return hit
    try:
        got = app_answer(role, png, prompt) if r["회사"] == "app" else ai_breaker.guard(lambda: ask_company(r, png, prompt, key), role)
    except Exception as e:
        with LOCK:
            k = "waiting" if isinstance(e, Waiting) else "skipped" if isinstance(e, ai_breaker.Unavailable) else "failed"
            u[k] = u.get(k, 0) + 1  # skipped 는 멈춘 뒤에만 생김
        raise
    with LOCK:
        u["calls"] += 1
        u["in_tokens"] += got.get("in_tokens") or 0
        u["out_tokens"] += got.get("out_tokens") or 0
    if saved:
        saved.parent.mkdir(parents=True, exist_ok=True)
        tmp = saved.with_suffix(f".{threading.get_ident()}.tmp")  # 반쯤 쓴 답을 다른 호출이 읽지 않게
        tmp.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, saved)
    return got


def ask_company(r: dict, png: bytes, prompt: str, key: str) -> dict:
    """회사마다 다른 답 모양을 하나로"""
    if r["회사"] == "claude":
        from picture_claude import describe
        return checked(describe(png, prompt, key, r["모델"], r["effort"], r["상한"]), r)
    if r["회사"] == "gemini":
        config = {"maxOutputTokens": r["상한"], "temperature": 0, "thinkingConfig": {"thinkingLevel": r["effort"]}}
        got = gemini_describe(png, key, r["모델"], prompt, config)
        if got["finish"] in GEMINI_BLOCKED:
            raise Blocked(f"Gemini {got['finish']}")
        return checked({"text": got["text"], "stop": got["finish"], "in_tokens": got["in_tokens"],
                        "out_tokens": (got["out_tokens"] or 0) + (got.get("thought_tokens") or 0)}, r)  # 생각 토큰도 출력으로 청구
    if r["회사"] == "url":
        return ask_url(r, png, prompt, key)
    if r["회사"] == "gemini-decision":  # prompt = 요청 본문(JSON) · 그림 없음 — 답 전체를 글로 돌려줌(layout_vote 가 읽음)
        req = urllib.request.Request(DECISION_URL, data=prompt.encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
        resp = call_with_retry(req)
        return {"text": json.dumps(resp, ensure_ascii=False), "stop": None,
                "in_tokens": (resp.get("usage") or {}).get("total_input_tokens"), "out_tokens": 0}
    raise ValueError(f"모르는 회사: {r['회사']}")


def checked(got: dict, r: dict) -> dict:
    """거절 · 잘린 답 · 빈 답은 성공이 아님 — 글로 넣거나 캐시하지 않게 여기서 올림(R4 #2 — 전엔 「(거절: …)」이 수식 글로 들어갔음)"""
    if got["stop"] == "refusal":
        raise Blocked(f"{r['모델']} 거절")
    if got["stop"] in ("max_tokens", "MAX_TOKENS"):
        raise Truncated(f"{r['모델']} 출력 상한에서 잘림")
    if not (got["text"] or "").strip():
        raise Blocked(f"{r['모델']} 빈 답")
    return got


def ask_url(r: dict, png: bytes, prompt: str, key: str) -> dict:
    """OpenAI 형식 chat/completions — OpenAI · Ollama · LM Studio · vLLM · OpenRouter … 가 같은 모양을 받음.
    shortcut: 출력 상한 · temperature 는 안 보냄(서버마다 받는 이름 · 값이 달라 거절함) — 끝없이 길게 답하는 서버가 나오면 그때 max_tokens 를 설정으로"""
    content = [{"type": "text", "text": prompt}]
    if png:
        content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}})
    headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {key}"} if key and key != NO_KEY else {})
    req = urllib.request.Request(r["주소"].rstrip("/") + "/chat/completions", headers=headers,
                                 data=json.dumps({"model": r["모델"], "messages": [{"role": "user", "content": content}]}).encode())
    resp = call_with_retry(req, NO_REDIRECT.open)  # 다른 주소로 옮기라는 답은 따르지 않음 — 키 머리글이 그 주소로 따라가지 않게
    choice, use = resp["choices"][0], resp.get("usage") or {}
    said = choice.get("message", {}).get("content") or ""
    text = ("".join(p.get("text", "") for p in said) if isinstance(said, list) else said).strip()
    if choice.get("finish_reason") == "length":  # 길이 한도로 잘림 — 스캔은 반씩 나눠 다시
        raise Truncated(f"{r['모델']} 출력 상한에서 잘림")
    if choice.get("finish_reason") == "content_filter" or not text:  # 막았거나 빈 답 — 그 칸 · 그림은 AI 없이(캐시 안 함)
        raise Blocked(f"{r['모델']} {choice.get('finish_reason') or '빈 답'}")
    return {"text": text, "stop": choice.get("finish_reason"), "in_tokens": use.get("prompt_tokens"), "out_tokens": use.get("completion_tokens")}


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # 따라가지 않음 → 3xx 가 HTTPError 로 올라옴


NO_REDIRECT = urllib.request.build_opener(_Stay)


def to_png(image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def asker(role: str, key: str | None = None):
    """ask(PIL 그림, 질문) → 답 글 — scan_read · picture_read 가 쓰는 모양"""
    key = key or key_for(role)
    return lambda image, prompt: call(role, to_png(image), prompt, key)["text"]


def gemini_describe(png: bytes, key: str, model: str, prompt: str = PROMPT, config: dict = GEMINI_CONFIG) -> dict:
    body = {"contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png).decode()}}]}],
            "generationConfig": config}
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
    resp = call_with_retry(req)
    use = resp.get("usageMetadata", {})
    return {"text": response_text(resp), "finish": resp["candidates"][0].get("finishReason"),
            "in_tokens": use.get("promptTokenCount"), "out_tokens": use.get("candidatesTokenCount"), "thought_tokens": use.get("thoughtsTokenCount", 0)}


def response_text(resp: dict) -> str:
    """막힌 답(finishReason RECITATION·SAFETY 등)은 parts 가 없음 → 빈 글. 이유는 호출한 쪽이 finish 로 남긴다."""
    parts = resp["candidates"][0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
