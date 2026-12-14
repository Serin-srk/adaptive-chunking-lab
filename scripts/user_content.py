"""정책 파일 content — 블록 종류마다 사용자가 정하는 자르기 방식 · 크기(적응형에서만 따름 · A5) · plan.md 3-4.

모양: {"content": {"<블록 종류>": 값}}
- 값이 글이면 방식: "text"(본문 규칙 K11 로) · "fixed@128|256|512|1024"(블록 자리 안 고정 창)
- 값이 사전이면 {"method"?: 위 방식, "unit"?: 크기, "piece"?: 크기} — 크기는 사다리 128 · 256 · 512 · 1024 만
  · method 없음(종류 규칙 그대로)일 때 정할 수 있는 크기: SIZE_KEYS (표 · 그림 = 조각만 · 수식 · 복합 = 단위만 · 제목 = 본문 크기를 따름)
  · method "text" 면 unit · piece 둘 다 · "fixed@n" 은 크기가 이름에 있음
  · unit · piece 를 둘 다 주면 piece ≤ unit
잘못이면 policy.load 가 변환 전에 멈춤.
"""
import functools

from content_blocks import KINDS

LADDER = (128, 256, 512, 1024)
FIXED = tuple(f"fixed@{n}" for n in LADDER)
CHOICES = ("text",) + FIXED
SIZE_KEYS = {"text": {"unit", "piece"}, "clause": {"unit", "piece"}, "list": {"unit", "piece"}, "table": {"piece"},
             "figure": {"piece"}, "formula": {"unit"}, "mixed": {"unit"}, "heading": set()}
SHAPE = f"블록 종류 {KINDS} 마다 방식 {CHOICES} 또는 {{\"method\"?, \"unit\"?, \"piece\"?}}(크기 {LADDER})"


def normalize(content: dict | None) -> dict[str, dict]:
    """{종류: {"method": 방식 | None, "unit": n | None, "piece": n | None}}"""
    return {k: {"method": v, "unit": None, "piece": None} if isinstance(v, str) else {"method": v.get("method"), "unit": v.get("unit"), "piece": v.get("piece")}
            for k, v in (content or {}).items()}


def error(content) -> str | None:
    """틀린 곳 한 줄 — 맞으면 None"""
    if not isinstance(content, dict):
        return f"content 는 사전 — {SHAPE}"
    for kind, v in content.items():
        if kind not in KINDS:
            return f"모르는 블록 종류 {kind!r}"
        if isinstance(v, str):
            v = {"method": v}
        if not isinstance(v, dict) or not set(v) <= {"method", "unit", "piece"}:
            return f"{kind}: 값은 방식 글 또는 {{method · unit · piece}}"
        method = v.get("method")
        if method is not None and method not in CHOICES:
            return f"{kind}: 방식 {method!r} — {CHOICES} 중 하나"
        if any(v.get(s) is not None and v[s] not in LADDER for s in ("unit", "piece")):
            return f"{kind}: 크기는 {LADDER} 중 하나"
        allowed = set() if method in FIXED else {"unit", "piece"} if method == "text" else SIZE_KEYS[kind]
        if extra := {s for s in ("unit", "piece") if v.get(s) is not None} - allowed:
            return f"{kind}: {sorted(extra)} 는 정할 수 없음(이 방식에서 정할 수 있는 크기 {sorted(allowed) or '없음'})"
        if v.get("unit") and v.get("piece") and v["piece"] > v["unit"]:
            return f"{kind}: piece {v['piece']} > unit {v['unit']}"
    return None


@functools.cache
def splitter(n: int):
    """Recursive n · 겹침 n/8 — 사용자가 정한 크기용(기본 128 · 256 도구와 같은 설정 · mixed.tools · structured.tools)"""
    from transformers import AutoTokenizer

    from recursive_at import RecursiveAt, Split
    return Split(RecursiveAt.from_huggingface_tokenizer(AutoTokenizer.from_pretrained("BAAI/bge-m3"), chunk_size=n, chunk_overlap=n // 8))


def sized(t, kind: str, key: str, default, split=None):
    """(크기, 자르는 도구) — 사용자가 이 종류 크기를 바꿨으면 그 크기와 그 크기 도구 · 아니면 기본값 · 기본 도구(출력 그대로)"""
    n = (t.size.get(kind) or {}).get(key)
    return (default, split) if n is None or n == default else (n, splitter(n))
