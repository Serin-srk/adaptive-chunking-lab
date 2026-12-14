"""그림 설명 시험 — Claude(기본 Haiku 5.5)로. Gemma T7 과 같은 그림·같은 질문(언어·캡션 넣은 CONTEXT_PROMPT).

실행(유료 — 사용자 승인 2026-11-25 「내꺼 클로드 api키로 하장」):
  uv run python scripts/picture_claude.py <그림 폴더> [모델] [--effort=low|medium|…]   → <폴더>/claude_<모델>_<effort>.jsonl
  --max-tokens=N = 출력 상한(생각 포함 · 기본 1024 — high 는 1024 에서 5/28 잘림, T34) → 이름 끝 _N
  --plain   = 캡션 없는 기본 질문(ai.PROMPT · T3-2 돌린 그림과 같은 조건) → claude_<모델>_<effort>_plain.jsonl
  --upright = 「똑바른가 예/아니오」(straighten.UPRIGHT_PROMPT, candidates 폴더에 · T4 ③) → upright_claude_<effort>.jsonl
키: scripts/gemini_key.py 의 claude_key() (환경변수 ANTHROPIC_API_KEY → 키체인 chunking-lab-anthropic)
SDK(anthropic)는 프로젝트 의존성이 아니어서 Gemini 와 같이 표준 라이브러리 HTTP 로 부른다.
"""
import base64
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai import PROMPT, call_with_retry  # noqa: E402 — 엔진 쪽(2026-12-13)

MODEL = "claude-haiku-5-5"
API_VERSION = "2026-10-21"  # 이 판에서는 temperature 를 보내면 400 — 그래서 온도 0 을 못 맞춤
EFFORT = "medium"  # 수식 읽기(formula_read)가 쓰는 값 — 그림 설명은 high 로 정함(2026-11-26 · --effort=high --max-tokens=2048). Haiku 5.5 는 생각이 늘 켜짐
MAX_TOKENS = 1024  # 생각 토큰도 이 안에 들어감. 설명 길이는 질문(「몇 문장」)으로 맞춤


MAX_B64, MAX_SIDE, FIT_SIDE = 10_000_000, 8000, 2576  # Claude API 비전 문서(2026-11-30 확인): 한 장 base64 10MB · 8000×8000px · Claude 4.7+ 는 긴 변 2,576px 로 줄여서 봄


def fit(png: bytes) -> bytes:
    """API 한도를 넘는 그림만 긴 변 2,576(모델이 어차피 보는 크기)으로 · 그래도 크면 더 줄임 — 한도 안이면 바이트 그대로(지금 결과 · AI 캐시 그대로)
    2026-11-30 F10: 큰 쪽 스캔(5,700×7,400px · PNG 17~21MB)이 400 으로 실패"""
    from PIL import Image, UnidentifiedImageError
    try:
        img = Image.open(io.BytesIO(png))
    except UnidentifiedImageError:  # 그림이 아닌 바이트(시험의 가짜 값) — 그대로 보내고 API 가 판단
        return png
    side = FIT_SIDE
    if 4 * ((len(png) + 2) // 3) <= MAX_B64 and max(img.size) <= MAX_SIDE:
        return png
    while True:
        scale = min(1.0, side / max(img.size))
        out = io.BytesIO()
        img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS).save(out, format="PNG")
        if 4 * ((out.tell() + 2) // 3) <= MAX_B64:
            return out.getvalue()
        side = int(side * 0.8)


def request_body(png: bytes, prompt: str, model: str = MODEL, effort: str = EFFORT, max_tokens: int = MAX_TOKENS) -> dict:
    png = fit(png) if png else png
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(png).decode()}}
    return {"model": model, "max_tokens": max_tokens, "output_config": {"effort": effort},
            "messages": [{"role": "user", "content": ([image] if png else []) + [{"type": "text", "text": prompt}]}]}  # 그림 없으면 글만(정답 검증 · 2026-11-30)


def reply_text(resp: dict) -> str:
    """text 블록만 잇는다(생각 블록은 뺀다). 거절이면 그 사실을 글로 남긴다."""
    if resp.get("stop_reason") == "refusal":
        return f"(거절: {(resp.get('stop_details') or {}).get('category')})"
    return "".join(b["text"] for b in resp.get("content", []) if b.get("type") == "text").strip()


def describe(png: bytes, prompt: str, key: str, model: str = MODEL, effort: str = EFFORT, max_tokens: int = MAX_TOKENS) -> dict:
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(request_body(png, prompt, model, effort, max_tokens)).encode(),
                                 headers={"content-type": "application/json", "x-api-key": key, "anthropic-version": API_VERSION})
    resp = call_with_retry(req)
    use = resp.get("usage", {})
    return {"text": reply_text(resp), "stop": resp.get("stop_reason"), "in_tokens": use.get("input_tokens"), "out_tokens": use.get("output_tokens")}


def claude_ask(effort: str = EFFORT, model: str = MODEL, max_tokens: int = MAX_TOKENS):
    """ask(PIL 그림, 질문) → 답 글 — picture_auto.describe_upright 에 끼우는 Haiku 판(gemini_ask 와 같은 모양)"""
    import io
    from gemini_key import claude_key
    key = claude_key()

    def ask(image, prompt: str) -> str:
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return describe(buf.getvalue(), prompt, key, model, effort, max_tokens)["text"]
    return ask


def run(folder: Path, model: str = MODEL, effort: str = EFFORT, prompt: str | None = None, name: str | None = None,
        max_tokens: int = MAX_TOKENS) -> Path:
    """prompt 를 주면 모든 그림에 그 질문, 없으면 그림마다 언어·캡션을 넣은 질문(T8)"""
    from gemini_key import claude_key
    ids = sample_ids(folder)
    key, prompts = claude_key(), {cid: prompt for cid in ids} if prompt else context_prompts(folder)
    out = folder / (name or f"claude_{model}_{effort}.jsonl")
    with out.open("w", encoding="utf-8") as fh:
        for cid in ids:
            start = time.perf_counter()
            got = describe((folder / "crops" / f"{cid}.png").read_bytes(), prompts[cid], key, model, effort, max_tokens)
            fh.write(json.dumps({"id": cid, "model": model, "effort": effort, **got, "sec": round(time.perf_counter() - start, 1)}, ensure_ascii=False) + "\n")
            fh.flush()
            print(cid, got["stop"], flush=True)
    return out


if __name__ == "__main__":
    from messages import lab_only
    context_prompts, sample_ids = lab_only("picture_test").context_prompts, lab_only("picture_test").sample_ids  # run 이 씀 — 옛 그림 시험은 명령줄에서만(엔진은 picture_test 를 안 읽음)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    effort = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--effort=")), EFFORT)
    if len(args) not in (1, 2):
        raise SystemExit(__doc__)
    model = args[1] if len(args) == 2 else MODEL
    if "--plain" in sys.argv:
        print(f"→ {run(Path(args[0]), model, effort, PROMPT, f'claude_{model}_{effort}_plain.jsonl')}")
    elif "--upright" in sys.argv:
        from straighten import UPRIGHT_PROMPT
        print(f"→ {run(Path(args[0]), model, effort, UPRIGHT_PROMPT, f'upright_claude_{effort}.jsonl')}")
    elif limit := next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--max-tokens=")), 0):
        print(f"→ {run(Path(args[0]), model, effort, name=f'claude_{model}_{effort}_{limit}.jsonl', max_tokens=limit)}")
    else:
        print(f"→ {run(Path(args[0]), model, effort)}")
