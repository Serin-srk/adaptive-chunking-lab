"""통합 문서 데이터 모델 · 메타데이터 스키마 판 1(조각 E · 내부 기록) — Chroma 를 몰라도 됨.

ID: doc_key(결과 폴더 안 자리) · doc_id(원본 sha256 = 내용 판) · run_id(처리 판) · unit_id(`{run_id}:u{n}`) · chunk_id(`{run_id}:{n}`).
"""
import hashlib
import json
import unicodedata
from pathlib import Path

SCHEMA = 1
SUFFIX = ".chunks.jsonl"


def doc_key(out: Path, chunks: Path) -> str:
    """결과 폴더 안 상대 경로(확장자 뺌 · NFC) — 같은 자리의 문서"""
    return unicodedata.normalize("NFC", str(chunks.relative_to(out)).removesuffix(SUFFIX))


def run_id(doc_id: str, method: str, embed_model: str, chunks_bytes: bytes) -> str:
    """처리 판 — 같은 문서라도 청크 내용 · 방식 · 임베딩 모델이 다르면 다름"""
    h = hashlib.sha256()
    for part in (doc_id, method, embed_model):
        h.update(part.encode() + b"\0")
    h.update(chunks_bytes)
    return h.hexdigest()[:16]


def chunk_id(run: str, i: int) -> str:
    return f"{run}:{i}"


def unit_id(run: str, unit: int) -> str:
    return f"{run}:u{unit}"


def metadata(row: dict, i: int, key: str, run: str, meta_file: str, embed_model: str) -> dict:
    """청크 줄 → Chroma 메타(값은 str · int · float · bool · 같은 모양 목록만 · 빈 값은 칸을 뺌)"""
    pages = [int(p) for p in row.get("pages") or []]
    loc = row.get("loc") or {}
    m = {"schema": SCHEMA, "doc_key": key, "doc_id": row["doc_id"], "run_id": run, "chunk_index": i, "source": row["source"],
         "format": row["format"], "method": row["method"], "tokens": int(row["tokens"]), "pages": pages,
         "page_first": min(pages) if pages else None, "page_last": max(pages) if pages else None,
         "pages_estimated": [int(p) for p in row.get("pages_estimated") or []], "headings": " > ".join(row.get("headings") or []),
         "labels": list(row.get("labels") or []), "figure_types": sorted({f["type"] for f in loc.get("figures") or []}),
         "unit_id": unit_id(run, row["unit"]) if "unit" in row else None, "section": row.get("section"), "kind": row.get("kind"),
         "ai_edited": bool(row.get("ai_edited")), "repaired": bool(row.get("repaired")),
         "loc": json.dumps(loc, ensure_ascii=False) if loc else None, "refs": json.dumps(row.get("refs") or []),
         "at": json.dumps(row.get("at")), "meta_file": meta_file, "embed_model": embed_model, "doc_fields": row.get("doc_fields")}
    return {k: v for k, v in m.items() if v is not None and v != [] and v != ""}


def where(filters: dict | None) -> dict | None:
    """{칸: 값} → Chroma where(하나면 그대로 · 둘 이상이면 $and) — 값이 dict 면 연산자 그대로({"$gte": 3})"""
    parts = [{k: v} for k, v in (filters or {}).items()]
    return None if not parts else parts[0] if len(parts) == 1 else {"$and": parts}
