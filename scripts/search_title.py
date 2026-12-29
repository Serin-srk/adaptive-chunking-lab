"""검색용 글(임베딩에 넣는 글)에만 「문서 첫 제목 > 가까운 소제목 > 」을 붙임 — 장부 S8 · 잰 범위에만: 적응형으로 자른 PDF · 논문은 뺌.

청크 파일의 embed · send 는 그대로(넘기는 글 · 채점도 그대로) · 붙인 문서 제목은 meta 의 search_title(없으면 안 붙임 — 옛 결과 · 다른 형식).
근거: 내부 기록 9차(재무 +0.1 · 위키 표 +9.7 · 한국어 +2.0%p · 논문은 손해인지 모름)
"""
import json
from pathlib import Path

from source_map import is_heading

METHOD = "adaptive@v1"


def pick(doc, suffix: str, method: str, genre: str) -> str | None:
    """이 문서에 붙일 제목(문서의 첫 제목) — 잰 범위가 아니거나 제목이 없으면 None"""
    if suffix.lower() != ".pdf" or method != METHOD or genre == "논문":
        return None
    return next((i.text for i, _ in doc.iterate_items() if is_heading(i) and i.text.strip()), None)


def saved(chunks: Path) -> str | None:
    """결과 폴더에 적힌 제목 — 청크 파일 옆 meta 의 search_title"""
    meta = chunks.with_name(chunks.name.replace(".chunks.jsonl", ".meta.json"))
    return json.loads(meta.read_text(encoding="utf-8")).get("search_title") if meta.is_file() else None


def texts(rows: list[dict], title: str | None) -> list[str]:
    """청크마다 임베딩에 넣을 글 — 제목이 없거나 첫 소제목 앞의 청크면 embed 그대로 · 두 제목이 같으면 한 번만"""
    near = [(r.get("headings") or [""])[-1] for r in rows]
    return [" > ".join([*dict.fromkeys([title, n]), r["embed"]]) if title and n else r["embed"] for r, n in zip(rows, near)]
