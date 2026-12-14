"""Router — 문서 처리 계획 · 결정 기록(meta 의 plan) · 내부 기록 2절.

방식 하나 고르기가 아니라 층마다 무엇을 왜 했는지 한곳에:
L0 파일 길(문서 · 표 목록 · 글만) · L1 파싱 · 전처리(확장자별 표 PARSING — 단계마다 이 확장자에 해당하나 · 했나) · L2 콘텐츠 처리(모드가 켜는 규칙
 · 블록 정책 요약 — 블록마다는 <이름>.blocks.jsonl) · L3 처리 모드 · L4 검색 조립 · L5 Fallback
- 모드 순서: 사용자 지정(--method) > 사용자 정책 파일 > 검증 완료 문서 종류 규칙(지금 꺼짐 — policy.DOC_TYPE_RULES) > 정책 기본(적응형 · 검증 완료 · 2026-12-02 — 안 되면 두 층 → 고정 256)
- 자동은 장부 「검증 완료」 규칙뿐 · 후보 규칙은 not_applied 에 까닭과 함께 적기만
"""
from pathlib import Path

import policy
import rules
from convert_docling import OCR_SUFFIXES

CONTENT = {"layered": ["K5", "K6", "K7"], "mixed": ["K5", "K8"], "adaptive": ["K11", "K12", "K13", "K14", "K15", "K16", "K17"]}   # 모드가 문서 안 표 · 수식 · 목록 · 조항 · 짧은 조각에 켜는 규칙
EXPAND = {"layered": "S4", "mixed": "S3", "adaptive": "S4"}
ALL, PDF = None, {".pdf"}  # 확장자 표 — None = 모든 형식 · 실제 동작은 각 단계 코드의 확장자 검사(enrich · repair · figures · docx_pages)
PARSING = [("OCR 언어", "P1", "ocr_lang_auto", OCR_SUFFIXES), ("스캔 페이지 AI 읽기", "P2", "scans", PDF), ("수식 AI 다시 읽기", "P4", "formulas", PDF),
           ("웹 페이지 메뉴 · 머리글 걸러내기", "P18", "web_chrome", {".html", ".htm"}), ("용어 없는 정의 목록 바꾸기", "P19", "web_chrome", {".html", ".htm"}), ("그림 설명 · 바로 세우기", "P5", "pictures", ALL), ("Docling 결과 정리", "P7", "clean", ALL), ("파싱 문제 자리 복구", "P13", "repair", PDF),
           ("그림 종류 나누기", "P16", "figures", ALL), ("원본 짝 고르기", "R3", "source_pick", {".docx", ".pdf"}), ("짝 PDF 에서 쪽 번호 빌려 오기", "P8", "pages_from", {".docx"})]


def rule_of(mode: str) -> str:
    return rules.METHOD_RULE.get(mode, "장부 밖(직접 고름)")


def not_applied(profile: dict) -> list[dict]:
    """profile 이 찾은 문서 종류 후보(C4 · C7 등) — 켜지 않은 까닭"""
    off = policy.DOC_TYPE_RULES
    return [{"rule": c["rule"], "methods": c["methods"], "why": c["why"], "status": c["status"],
             "reason": (f"문서 종류 규칙 꺼짐 — {off['why']}" if not off["on"] and c["rule"] in off["rules"] else f"장부 상태 {c['status']}")}
            for c in profile.get("candidates", []) if c["rule"] != rules.METHOD_RULE[policy.FALLBACK_MODE]]


def mode(path: Path, asked: str | None, profile: dict, user: dict | None) -> dict:
    """처리 모드와 출처 — 결정은 profile 을 보고 하되, 꺼진 규칙은 기록만"""
    base = {"policy": policy.VERSION, "not_applied": not_applied(profile)}
    if asked:
        return base | {"mode": asked, "source": "사용자 지정(--method)", "rule": rule_of(asked), "why": "사용자가 고름"}
    if pick := policy.user_choice(path, user):
        return base | {"mode": pick[0], "source": "사용자 정책 파일", "rule": rule_of(pick[0]), "why": pick[1]}
    return base | {"mode": policy.DEFAULT_MODE, "source": "정책 기본", "rule": rule_of(policy.DEFAULT_MODE), "why": "검증 완료 기본값"}


def parsing(info: dict, ext: str = "") -> list[dict]:
    """L1 — 확장자 표대로 단계마다 기록: 해당하고 meta 의 그 칸에 기록이 있으면 그 칸을 가리킴 · 이 확장자에 해당 없으면 까닭과 함께"""
    out = []
    for step, rid, key, exts in PARSING:
        v, r = info.get(key), rules.BY_ID.get(rid)
        fits = exts is None or not ext or ext in exts
        if fits and v in (None, {}, []):
            continue  # 해당하는데 기록 없음(옵션 · 조건으로 안 탐) — 지금처럼 뺌
        out.append({"step": step, "rule": rid, "status": r["status"] if r else "—", "meta": key} | ({} if fits else {"applies": False, "why": f"{ext} 에는 해당 없음"}))
    return out


def record(decision: dict | None, selection: dict, info: dict, profile: dict | None, route: str = "문서", ext: str = "") -> dict:
    """meta 의 plan — 층마다 무엇을 왜 했나 · Fallback 은 어디서 무엇으로"""
    used = selection["used"]
    fam = used.split("@")[0]
    steps = selection.get("chain") or ([{"rule": selection.get("rule"), "to": used, "why": selection["why"]}] if selection.get("fallback") else [])  # chain = 단계마다(적응형 → 두 층 → 고정 256)
    fallback = [{"where": s["rule"], "to": s["to"], "why": s["why"]} for s in steps]
    return {"policy": policy.VERSION, "file_route": route,
            "parsing": parsing(info, ext),
            "mode": (decision or {}) | {"used": used, "used_rule": selection.get("rule")},
            "content_rules": [{"rule": r, "what": rules.BY_ID[r]["rule"], "status": rules.BY_ID[r]["status"]} for r in CONTENT.get(fam, [])],
            "blocks": {k: c[k] for k in ("policy", "status", "blocks", "clause_doc", "user_content") if k in c} if (c := info.get("content")) else None,
            "expand": EXPAND.get(fam), "fallback": fallback, "uncertain": (profile or {}).get("uncertain", [])}
