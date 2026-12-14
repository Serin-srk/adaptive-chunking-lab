"""Docling 변환이 실패했을 때 글만 뽑아 자르기(Fallback ② · 장부 F1 · K4) — pipeline.py 에서 떼어 냄(2026-11-28 조각 P · 줄 수 상한)."""
from pathlib import Path

from messages import t

TEXT_FILES = {".txt", ".md", ".csv"}  # Docling 이 못 읽어도 글을 그대로 읽을 수 있는 형식(Fallback ②)


def plain_text(path: Path, why: str) -> tuple[list[tuple[int | None, str]], str]:
    """Docling 이 실패했을 때 글만: PDF 는 쪽마다 글자층, 글 파일은 그대로. ([(쪽, 글)], 뽑은 방법)"""
    if path.suffix.lower() == ".pdf":
        import pypdfium2
        pdf = pypdfium2.PdfDocument(path)
        try:
            return [(i + 1, pdf[i].get_textpage().get_text_range()) for i in range(len(pdf))], "PDF 글자층(pypdfium2)"
        finally:
            pdf.close()
    if path.suffix.lower() in TEXT_FILES:
        return [(None, path.read_text(encoding="utf-8", errors="replace"))], "글 파일 그대로"
    raise SystemExit(t("cant_read", why=why, suffix=path.suffix))


def plain_rows(pieces: list[tuple[int | None, str]], tokenizer, base: dict | None = None) -> list[dict]:
    """글만 뽑은 글을 쪽마다 Recursive 256/32 로(Fallback ② · 글만일 때 고정 256 보다 +3.1%p — 내부 기록)"""
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    split = RecursiveCharacterTextSplitter.from_huggingface_tokenizer(tokenizer.tokenizer, chunk_size=256, chunk_overlap=32).split_text
    rows = [(page, piece) for page, text in pieces for piece in split(text) if piece.strip()]
    return [{"id": i, "embed": s, "send": s, "tokens": tokenizer.count_tokens(s), "headings": [], "refs": [], "pages": [p] if p else [], "kind": "text"}
            | (base or {}) | {"labels": [], "at": None, "ai_edited": False, "loc": None} for i, (p, s) in enumerate(rows)]  # 요소가 없어 위치도 없음(쪽만)
