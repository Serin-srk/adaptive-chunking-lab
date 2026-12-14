"""Router 정책 — 판 하나(V-F 전에 고정 · 바꾸면 VERSION 을 올리고 내부 기록 에 까닭) · 내부 기록

- 기본 처리 모드는 current.DEFAULT(적응형 · 장부 K18 검증 완료 — 2026-12-02 A7 새 묶음 손해 없음 +3.8%p · 사용자 승인 · 판 c)
- 1차 Fallback current.FIRST_FALLBACK(두 층 · K3 · 2026-11-30 V-F 통과) · 최종 Fallback current.FALLBACK(고정 256 · 장부 K1 검증 완료)
- 문서 종류별 자동 전략(C4 조항식 · C7 표 위주)은 끔 — V1 분류 검증 부족(표 위주 재현 5/12 · 2026-11-30)
- 사용자 정책 파일(JSON · 선택): {"default": "<모드>", "files": [{"match": "<glob>", "method": "<모드>"}], "content": {"<블록 종류>": 방식 | {method · unit · piece}}}
  — 사용자 지정은 장부 상태와 상관없이 따름(기록만) · content 는 적응형(adaptive@v1)에서 블록 종류마다 자르기 · 크기를 덮어씀(두 층은 안 따르고 기록만 · 모양 user_content.py · A5)
"""
import fnmatch
import json
from pathlib import Path

import current
from messages import t
import rules
import user_content

VERSION = "2026-12-02-c"  # a = 두 층 잠정(V-F 전) · b = V-F 통과로 확정(처리는 a 와 같음) · c = 기본 적응형 · 1차 Fallback 두 층
DEFAULT_MODE, FIRST_FALLBACK_MODE, FALLBACK_MODE = current.DEFAULT, current.FIRST_FALLBACK, current.FALLBACK
SIZED = ("fixed", "recursive", "mixed")  # 사용자가 고를 수 있는 크기 방식 — 크기는 user_content.LADDER
DOC_TYPE_RULES = {"on": False, "rules": ["C4", "C7"], "why": "문서 종류 분류 검증 부족(V1 45문서: 표 위주 재현 5/12 · 불확실 33%) — 기록 · 설명용만"}


def check() -> None:
    """기본 모드 · Fallback 둘은 반드시 장부의 「검증 완료 · 자동」 — 아니면 돌지 않음"""
    for what, mode in (("Fallback", FALLBACK_MODE), ("1차 Fallback", FIRST_FALLBACK_MODE), ("기본", DEFAULT_MODE)):
        rule = rules.BY_ID[rules.METHOD_RULE[mode]]
        if not (rule["auto"] and rule["status"] == "검증 완료"):
            raise SystemExit(t("ledger_not_auto", what=what, mode=mode, id=rule["id"], status=rule["status"]))


def allowed(method: str | None) -> None:
    """사용자가 고를 수 있는 엔진 방식만 — 옛 비교 실험 방식(hybrid · semantic · page 등 16개)은 막음(2026-12-11 사용자 「막아」 · 코드는 실험 도구용으로 남김)"""
    name, _, size = (method or "").partition("@")
    if method is None or method in (DEFAULT_MODE, FIRST_FALLBACK_MODE) or (name in SIZED and size in map(str, user_content.LADDER)):
        return
    ladder = "|".join(map(str, user_content.LADDER))
    raise SystemExit(t("method_not_allowed", method=method, choices=f"{DEFAULT_MODE} · {FIRST_FALLBACK_MODE} · {'|'.join(SIZED)}@{ladder}"))


def load(path: Path | None, method: str | None = None) -> dict | None:
    """--method 와 사용자 정책 파일 — 고를 수 있는 방식인지(allowed) · 파일 모양을 여기서 봄"""
    allowed(method)
    if path is None:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(not isinstance(f, dict) or not {"match", "method"} <= set(f) for f in data.get("files", [])):
        raise SystemExit(t("policy_shape", path=path))
    if err := user_content.error(data.get("content", {})):
        raise SystemExit(t("policy_content", path=path, err=err, shape=user_content.SHAPE))
    for m in modes(data):
        allowed(m)
    return data | {"path": str(path)}


def modes(user: dict | None) -> list[str]:
    return [m for m in [(user or {}).get("default")] + [f["method"] for f in (user or {}).get("files", [])] if m]


def user_choice(path: Path, user: dict | None) -> tuple[str, str] | None:
    """(모드, 까닭) — 파일 규칙이 먼저 · 그다음 정책 파일의 default · 없으면 None"""
    if not user:
        return None
    for f in user.get("files", []):
        if fnmatch.fnmatch(path.name, f["match"]) or fnmatch.fnmatch(str(path), f["match"]):
            return f["method"], f"정책 파일 {user['path']} — {f['match']}"
    return (user["default"], f"정책 파일 {user['path']} — default") if user.get("default") else None
