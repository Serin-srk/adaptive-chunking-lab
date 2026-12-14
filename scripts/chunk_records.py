"""청크 줄 만들기 — 방식의 결과(rows · parents) → 모든 방식 같은 칸의 청크 기록(pipeline.py 에서 떼어 냄 · 2026-11-29 R4 · 파일 300줄 상한).
pipeline.records · doc_fields · ai_refs · given_at · pages 로도 부름(그대로 다시 내보냄)."""
import hashlib
import unicodedata
from pathlib import Path

from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer

import content_policy
import locations
import picture_read
import repair
import strategies as strat
from source_map import locate


def pages(items, page_of: dict[str, int]) -> list[int]:
    """청크의 쪽 — Docling 쪽 정보, 없으면 빌려 온 쪽(워드 + 짝 PDF)"""
    return sorted({p.page_no for it in items for p in getattr(it, "prov", [])} | {page_of[it.self_ref] for it in items if it.self_ref in page_of})


def doc_fields(path: Path, method: str) -> dict:
    """모든 청크 줄에 같이 붙는 문서 칸(벡터 DB 메타로도 씀 — 조각 A · 내부 기록)"""
    return {"doc_id": hashlib.sha256(path.read_bytes()).hexdigest(), "source": unicodedata.normalize("NFC", path.name),
            "format": path.suffix.lower().lstrip("."), "method": method}


def ai_refs(doc, changes: list[dict]) -> set[str]:
    """AI 가 글을 쓴 요소 — 스캔 · 수식이 바꾼 칸 + AI 그림 설명(그림 속 글 · 글자층 복구는 아님) + 복구 중 AI 가 한 것만"""
    plain = (picture_read.INNER_TEXT, repair.REPAIRED)
    pics = {p.self_ref for p in doc.pictures if p.meta and p.meta.description and p.meta.description.created_by not in plain}
    return pics | {c["ref"] for c in changes if c.get("ref") and (c["step"] != "복구" or c.get("ai"))}


def given_at(rows: list[dict], source: str) -> list:
    """자르는 쪽이 넘긴 자리(at 칸 — 고정 길이 · 섞음 · 두 층 · 글 자르기)를 그대로(None 이면 한 덩어리가 아니라는 뜻 — 찾지 않음),
    at 칸이 없는 방식(Docling 청커 — 실험용)만 본문 글에서 찾음(조각 K)"""
    if not source:
        return [None] * len(rows)
    if all("at" in r for r in rows):
        return [r["at"] for r in rows]
    return locate([r["text"] for r in rows], source)


def records(result: dict, tokenizer: HuggingFaceTokenizer, page_of: dict[str, int] | None = None, doc=None,
            base: dict | None = None, ai: set[str] = frozenset(), path: Path | None = None, guessed: set[str] = frozenset(),
            fixed: set[str] = frozenset()) -> list[dict]:
    """방식의 결과(rows · parents) → 청크 기록. embed = 임베딩할 글, send = 답변 모델에 넘길 글(부모가 있으면 부모).
    at = 청크 본문(embed 앞에 붙인 제목 제외)의 본문 글(source_text — <이름>.docling.json 에서 다시 만듦) 속 자리 — 자르는 쪽이 넘긴 자리(given_at), 없으면 공백 차이를 무시하고 찾음(`source_map.locate`) · 못 찾으면(머리 반복 등) None"""
    parents, rows = result.get("parents", []), result["rows"]
    source, spans = strat.source_text(doc) if doc is not None else ("", [])
    ats = given_at(rows, source)
    index = locations.Index(doc, path, source, spans) if doc is not None and path else None  # 확장자별 원본 위치(loc)
    out = []
    for i, (r, at) in enumerate(zip(rows, ats)):
        send = parents[r["parent"]]["text"] if "parent" in r else r["text"]
        refs = [it.self_ref for it in r["items"]]
        sure = pages([it for it in r["items"] if it.self_ref not in guessed], page_of or {})
        out.append({"id": i, "embed": r["context"], "send": send, "tokens": tokenizer.count_tokens(r["context"]),
                    "headings": r["headings"], "refs": refs, "pages": pages(r["items"], page_of or {}),
                    "pages_estimated": sorted(set(pages(r["items"], page_of or {})) - set(sure))}  # 짝 PDF 에서 앞 쪽을 따라 추정한 쪽(실측 아님)
                   | {k: r[k] for k in ("kind", "unit", "section", *content_policy.MARKS) if k in r}  # unit · section: 두 층의 조각 → 단위 · MARKS: 블록 정책(A2)
                   | (base or {}) | {"labels": sorted({it.label.value for it in r["items"]}), "at": list(at) if at else None,
                                     "ai_edited": bool(ai & set(refs)), "repaired": bool(fixed & set(refs)),  # R2 복구가 고치거나 더한 요소가 듦
                                     "loc": index.of(r["items"], r.get("cuts") or ([at] if at else [])) if index else None})
    return out
