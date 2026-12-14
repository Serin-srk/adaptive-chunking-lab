"""원본 글 따로 읽기 — 워드 · PPT · HTML(V 앞 보완 · 2026-11-29 · 내부 기록).

파싱 누락 감지(quality.parse_check)의 「원본」 쪽 — Docling 이 이미 쓰는 라이브러리만(python-docx · python-pptx · BeautifulSoup) · 새 의존성 없음.
read(path) → (units, unread, text)
- units: [{"where": "문단 12" · "표 3" · "슬라이드 4" · "슬라이드 4 노트" · "블록 7 <td>", "text"}] — 원본의 글 단위(자리를 사람이 찾을 수 있게)
- unread: {종류: 수} — 원본에 있지만 글로 대조할 수 없는 것(그림 · 차트 · SmartArt · 개체 · 수식 등) → 「미검증」으로 기록(통과로 안 셈)
- 워드 머리말 · 꼬리말 · 각주 · 글상자 호환용 사본(mc:Fallback)은 대조하지 않음(Docling 은 furniture 로 따로 둠 — 거짓 누락 막기) · 지운 글(고친 기록)은 안 셈
"""
import re
import unicodedata
from collections import Counter
from pathlib import Path

import docx_map
import html_chrome

SUFFIXES = {".docx", ".pptx", ".html", ".htm"}
BLOCKS = ("p", "li", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "dt", "dd", "caption", "blockquote", "figcaption", "summary")
HIDDEN = ("script", "style", "noscript", "template", "head")
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
MEDIA = {"img": "그림", "svg": "그림(svg)", "canvas": "그림(canvas)", "iframe": "끼운 페이지", "object": "개체", "embed": "개체", "video": "영상", "audio": "소리"}
WORD_NS = {"{http://schemas.openxmlformats.org/drawingml/2006/picture}pic": "그림", "{http://schemas.openxmlformats.org/drawingml/2006/chart}chart": "차트",
           "{http://schemas.openxmlformats.org/drawingml/2006/diagram}relIds": "SmartArt", f"{docx_map.W}object": "개체(OLE)",
           f"{docx_map.M}oMath": "수식(글로 대조 안 함)"}
GRAM, MIN_GRAMS, LOST = 8, 5, 0.5  # 글자 8묶음 · 12자 이상 단위만 · 그 단위 8묶음의 절반 넘게 Docling 글에 없으면 「누락」(가정 · parse-detect.md)


def read(path: Path) -> tuple[list[dict], dict, str]:
    """(단위, 글로 대조 못 하는 것의 수, 원본 글 전체)"""
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        return page(path)
    if suffix not in (".docx", ".pptx"):
        raise ValueError(f"원본 글을 읽는 길이 없는 형식: {suffix}")
    units, unread = word(path) if suffix == ".docx" else slides(path)
    return units, unread, " ".join(u["text"] for u in units)


def word(path: Path) -> tuple[list[dict], dict]:
    """본문 문단 · 표 글(R1 의 docx_map 과 같은 w:t 읽기) — 다만 글상자의 「호환용 사본」(mc:Fallback)은 뺌(같은 글이 두 번 →
    거짓 누락 · textbox.docx 에서 봄) · R1 은 문단 번호가 바뀌지 않게 그대로 둠 · 글로 대조 못 하는 것의 수"""
    import docx
    body = docx.Document(str(path)).element.body
    fallback = lambda el: any(a.tag == FALLBACK for a in el.iterancestors())  # noqa: E731
    own = lambda t: next(t.iterancestors(f"{docx_map.W}p"), None)  # noqa: E731 — 글상자 글은 글상자 문단에서만 셈(바깥 문단에 또 세지 않음)
    units, para, table = [], 0, 0
    for el in body.iter(f"{docx_map.W}p", f"{docx_map.W}tbl"):
        if fallback(el) or any(a.tag == f"{docx_map.W}tbl" for a in el.iterancestors()):
            continue
        text = docx_map.norm("".join(t.text or "" for t in el.iter(f"{docx_map.W}t") if not fallback(t) and (el.tag == f"{docx_map.W}tbl" or own(t) is el)))
        if el.tag == f"{docx_map.W}tbl":
            table += 1
            units.append({"where": f"표 {table}", "text": text})
        else:
            para += 1
            units.append({"where": f"문단 {para}", "text": text})
    unread = Counter(WORD_NS[el.tag] for el in body.iter(*WORD_NS) if not fallback(el))
    return [u for u in units if u["text"].strip()], dict(unread)


def slides(path: Path) -> tuple[list[dict], dict]:
    """슬라이드마다 도형 글 · 표 칸(묶음 도형 안까지) + 노트(Docling 은 notes 층으로 읽음) · 그림 · 차트는 수만"""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    units, unread = [], Counter()

    def walk(shapes, out: list[str]) -> None:
        for sh in shapes:
            kind = getattr(sh, "shape_type", None)
            if kind == MSO_SHAPE_TYPE.GROUP:
                walk(sh.shapes, out)
                continue
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                out.append(sh.text_frame.text)
            if getattr(sh, "has_table", False) and sh.has_table:
                out += [c.text for row in sh.table.rows for c in row.cells]
            if getattr(sh, "has_chart", False) and sh.has_chart:
                unread["차트"] += 1
            elif kind == MSO_SHAPE_TYPE.PICTURE:
                unread["그림"] += 1
            elif kind in (MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT, MSO_SHAPE_TYPE.LINKED_OLE_OBJECT):
                unread["개체(OLE)"] += 1
    for n, slide in enumerate(Presentation(str(path)).slides, 1):
        texts: list[str] = []
        walk(slide.shapes, texts)
        if " ".join(texts).strip():
            units.append({"where": f"슬라이드 {n}", "text": " ".join(texts)})
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if notes is not None and notes.text.strip():
            units.append({"where": f"슬라이드 {n} 노트", "text": notes.text})
    return units, dict(unread)


def page(path: Path) -> tuple[list[dict], dict, str]:
    """보이는 글 전부(전체 대조) · 맨 안쪽 글 덩어리(p · li · td …)마다 단위(자리 찾기) · 그림 · 개체는 수만"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    for tag in soup(list(HIDDEN)) + html_chrome.chrome(soup)[0]:  # Docling 에 안 넘긴 페이지 틀(P18)도 대조에서 뺌
        tag.decompose()
    unread = Counter(MEDIA[t.name] for t in soup.find_all(list(MEDIA)))
    units = [{"where": f"블록 {n} <{el.name}>", "text": el.get_text(" ", strip=True)}
             for n, el in enumerate(soup.find_all(list(BLOCKS)), 1) if el.find(list(BLOCKS)) is None]
    return [u for u in units if u["text"]], dict(unread), " ".join(soup.get_text(" ").split())


def squash(text: str) -> str:
    """글자 · 숫자만 · 소문자 · NFKC — 띄어쓰기 · 문장부호 차이를 무시(워드 원본 글은 R1 이 띄어쓰기를 지움)"""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text or "").lower() if ch.isalnum())


def grams(text: str) -> set[str]:
    t = squash(text)
    return {t[i:i + GRAM] for i in range(len(t) - GRAM + 1)}


def missing(units: list[dict], got: str) -> list[dict]:
    """Docling 글에 글자 8묶음이 절반 넘게 없는 원본 단위(자리 · 글 앞부분 · 남은 몫) — 전체 글자 대조는 문서 전체만 보므로 자리를 못 짚음"""
    have, out = grams(got), []
    for u in units:
        want = grams(u["text"])
        if len(want) < MIN_GRAMS:
            continue
        kept = len(want & have) / len(want)
        if kept < LOST:
            out.append({"where": u["where"], "head": " ".join(u["text"].split())[:80], "kept": round(kept, 2)})
    return out


def numbers_kept(want: str, got: str) -> tuple[float | None, list[str]]:
    """원본 숫자가 Docling 글에 있나 — 띄어쓰기를 무시하고 찾음(워드는 이웃 글 조각 · 칸이 붙어 「2016」+「012」가 한 숫자로 읽힘 — 8문서 거짓 경고)"""
    found = [n for n in re.findall(r"\d+", unicodedata.normalize("NFKC", want))]
    if not found:
        return None, []
    have = squash(got)
    lost = [n for n in found if n not in have]
    return round(1 - len(lost) / len(found), 4), lost

