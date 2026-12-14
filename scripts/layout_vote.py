"""문서 생김새 4칸 — 규칙 · 디시젼 · Haiku 셋 중 둘 투표(파이프라인 profile.kind · 2026-12-02 사용자 「붙여」).

근거: 내부 기록 「6차」 — 새 묶음 67 에서 확정 중 94.7% · 윌슨 0.856 · 애매 14.9%(규칙만 79.6%).
- 질문은 정답 기준서를 영어로 옮긴 것 — 잰 글 그대로(바꾸면 다시 재야 함)
- 디시젼(Gemini Decision 1 · ai.ROLES 「분류 디시젼」): PDF 처음 · 가운데 · 끝 3쪽 PDF / 그 밖 Docling 글 앞 · 가운데 · 뒤 4,000자씩 · 확신 0.7 미만은 표 없음
- Haiku(ai.ROLES 「분류」): PDF 같은 3쪽을 나란히 붙인 그림 / 그 밖 같은 글 발췌 · 「unsure」 · 다른 말은 표 없음
- 같은 칸이 둘 이상이면 확정, 아니면 애매 · AI 둘 다 못 부르면(키 없음 · 오류) 규칙 그대로 · 짧은 문서(default)는 안 물음
- 유료 · 외부 전송(문서당 약 $0.0007 · 3쪽 또는 글 발췌) · 답은 AI 캐시(ai.call)
"""
import base64
import io
import json
import re
from pathlib import Path

import ai
from messages import t, word

KINDS = ("table", "slides", "clause", "prose")
CUTOFF = 0.7  # 디시젼 확신도 — T17 에서 정함 · 6차에서 이 값으로 잼
SLICE_CHARS = 4000

# 정답 기준서 4칸 · 경계 규칙을 영어로 옮김(2026-12-02 · 5차에서 고정 · 6차에서 잰 글)
CRITERIA = {
    "table": "The main information is in tables (including tables printed as images and numeric charts); the text only "
             "introduces, summarises or annotates them. If every table were deleted, most of the information would be gone. "
             "Annual financial reports whose statements and note tables are about half of the document count here.",
    "slides": "Made as presentation screens: each page is a title with short bullets, pictures or tables, whatever the file "
              "format (PowerPoint, or a deck exported to PDF). Page orientation does not matter; a text-heavy deck is still slides.",
    "clause": "A normative document whose body itself is a sequence of articles, sections, clauses or numbered paragraphs "
              "(or unnumbered headed units) that each set rights, obligations or conditions: laws, regulations, terms of "
              "service, licences, contracts, indentures, including their definitions sections.",
    "prose": "Everything else: running text that argues or explains, such as papers, reports, guides, articles, and wiki, "
             "Notion or web pages printed to PDF.",
}
BOUNDARY = ("Boundary rules: a report with many numbers or charts is prose when the text carries the argument; a guide or "
            "commentary that quotes contracts or laws is prose unless the quoted clauses are more than half of it; fill-in "
            "forms, application forms and templates are prose; Notion, wiki or web pages printed to PDF are prose even with "
            "short pages; a mixed document takes the class of its largest part; scanned documents are judged by how they look. "
            "Ignore cover pages, tables of contents and signature blocks.")
INSTRUCTIONS = ("The input is a sample of one document: its beginning, middle and end. Which class does the whole document "
                "belong to? " + BOUNDARY)
DECISION_Q = {"layout": {"type": "choice", "instructions": INSTRUCTIONS, "criteria": CRITERIA}}
HAIKU_PROMPT = ("Classify one document into exactly one layout class.\n\n"
                + "\n".join(f"- {k}: {v}" for k, v in CRITERIA.items()) + f"\n\n{BOUNDARY}\n\n{{shown}}\n\n"
                "Reply with one word only: table, slides, clause or prose — or unsure if it truly sits between two classes.")


def word_pick(text: str) -> str | None:
    """Haiku 답의 첫 낱말이 네 칸 중 하나면 그 칸 · 「unsure」 · 거절 · 빈 답은 None"""
    first = re.sub(r"[^a-z]", "", (text.split() or [""])[0].lower())
    return first if first in KINDS else None


def decision_pick(resp: dict) -> str | None:
    """디시젼 답 — 빈 답 · 확신도 < CUTOFF 는 None"""
    ans = (resp.get("answers") or {}).get("layout") or {}
    return ans["choice"] if ans.get("choice") in KINDS and ans.get("confidence", 0) >= CUTOFF else None


def majority(votes: list) -> str | None:
    """같은 칸이 둘 이상이면 그 칸"""
    return next((k for k in KINDS if votes.count(k) >= 2), None)


def pages(pdf: Path) -> list[int]:
    import pypdfium2 as pdfium
    n = len(pdfium.PdfDocument(pdf))
    return sorted({0, n // 2, n - 1})


def three_pages_pdf(pdf: Path) -> bytes:
    import pypdfium2 as pdfium
    src, dst, buf = pdfium.PdfDocument(pdf), pdfium.PdfDocument.new(), io.BytesIO()
    dst.import_pages(src, pages(pdf))
    dst.save(buf)
    return buf.getvalue()


def three_pages_png(pdf: Path, height: int = 1100) -> bytes:
    import pypdfium2 as pdfium
    from PIL import Image
    doc = pdfium.PdfDocument(pdf)
    shots = []
    for i in pages(pdf):
        img = doc[i].render(scale=2).to_pil().convert("RGB")
        shots.append(img.resize((max(1, round(img.width * height / img.height)), height)))
    sheet = Image.new("RGB", (sum(s.width for s in shots), height), "white")
    x = 0
    for s in shots:
        sheet.paste(s, (x, 0))
        x += s.width
    return ai.to_png(sheet)


def excerpts(doc) -> str:
    """Docling 글 앞 · 가운데 · 뒤 4,000자씩(짧으면 앞 4,000자)"""
    from source_map import source_text
    text = source_text(doc)[0]
    mid = max(0, len(text) // 2 - SLICE_CHARS // 2)
    parts = [text[:SLICE_CHARS]] if len(text) <= 3 * SLICE_CHARS else \
        [text[:SLICE_CHARS], text[mid:mid + SLICE_CHARS], text[-SLICE_CHARS:]]
    return "\n\n[…]\n\n".join(parts)


def decision_body(path: Path, doc) -> dict:
    model = ai.ROLES["분류 디시젼"]["모델"]
    if path.suffix.lower() == ".pdf":
        data = base64.b64encode(three_pages_pdf(path)).decode()
        return {"model": model, "input": [{"type": "document", "data": data, "mime_type": "application/pdf"}], "questions": DECISION_Q}
    return {"model": model, "input": excerpts(doc), "questions": DECISION_Q}


def haiku_input(path: Path, doc) -> tuple[bytes, str]:
    if path.suffix.lower() == ".pdf":
        return three_pages_png(path), HAIKU_PROMPT.format(shown="The image shows the first, middle and last pages side by side.")
    return b"", HAIKU_PROMPT.format(shown="Text excerpts (beginning, middle, end, separated by […]):\n\n" + excerpts(doc))


def ask_both(doc, path: Path) -> tuple[str | None, str | None, list[str]]:
    """(디시젼 칸, Haiku 칸, 못 부른 까닭) — 한쪽이 실패해도 다른 쪽은 부름"""
    import enrich
    picks, notes = [], []
    for role in ("분류 디시젼", "분류"):
        key = enrich.has_key(t("skip_vote", role=word(role)), role)
        if not key:
            picks.append(None)
            notes.append(f"{role}: 키 없음")
            continue
        try:
            if role == "분류":
                png, prompt = haiku_input(path, doc)
                picks.append(word_pick(ai.call(role, png, prompt, key)["text"]))
            else:
                picks.append(decision_pick(json.loads(ai.call(role, b"", json.dumps(decision_body(path, doc)), key)["text"])))
        except Exception as e:  # 그 표만 없음 — 까닭은 meta 에(분류는 기록용이라 처리를 멈추지 않음)
            picks.append(None)
            notes.append(f"{role}: {type(e).__name__}: {str(e)[:120]}")
    return picks[0], picks[1], notes


def classify(doc, path: Path, kind: str, sure: bool) -> tuple[str, bool, dict]:
    """(칸, 확실한가, 기록) — 규칙 답(kind · sure)에 AI 둘을 더해 투표"""
    if kind == "default":
        return kind, sure, {"by": "짧은 문서 — 분류 안 함"}
    d, h, notes = ask_both(doc, path)
    rec = {"votes": {"규칙": kind, "디시젼": d, "Haiku": h}, "rule": {"layout": kind, "sure": sure}, "notes": notes}
    if d is None and h is None and len(notes) == 2:  # AI 를 하나도 못 부름 → 규칙 그대로
        return kind, sure, rec | {"by": "layout_class 규칙(AI 못 부름)"}
    best = majority([kind, d, h])
    return best or kind, best is not None, rec | {"by": "셋 중 둘 투표(규칙 · 디시젼 · Haiku)"}
