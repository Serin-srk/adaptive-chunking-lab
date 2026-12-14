"""파싱 오류 감지 · 선택적 복구(조각 R2) — 파이프라인이 Docling 변환(+ AI 단계) 뒤 · 자르기 전에 부름.

**파싱 단계 문제만**(청킹 문제는 품질 점검표 quality.json) · **원본에 있는 것만 되살림**(PDF 글자층 · 다시 한 OCR · Docling 재처리 — 지어내지 않음).
감지(쪽 · 요소마다, PDF):
- 글 누락: 쪽의 글자층 글자가 Docling 쪽 글(머리말 · 꼬리말 포함)에 LOSS 미만으로 남음
- 표 글 누락: 표 자리 안 글자층 글자가 표 칸 글에 LOSS 미만
- 그림 속 글 누락: 그림 자리 안 글자층 글이 있는데 그림에 설명 · 속 글이 없음
- OCR 의심: 스캔 쪽(글자층 20자 미만) 글에서 이상한 낱말(글자 · 숫자 섞임 · 홑글자 · 깨진 글자 · 기호 덩어리) 몫이 ODD 이상
- 빈 수식: 수식 요소 글이 비었음
복구(문제 자리만 · 한 번씩 · 나아졌을 때만 바꿈 · 아니면 그대로 = Fallback):
- 그림 속 글 ← 그림 자리 글자층(규칙) · 글 누락 ← 빠진 글자층 줄을 그 쪽 마지막 요소 뒤에 새 요소로(규칙 · 기존 요소 번호 그대로)
- 표 ← 그 쪽만 Docling 다시(칸 맞춤 끔) · 표 자리 글자층에 더 맞으면 그 표 칸만 바꿈
- OCR 의심 ← 그 쪽만 더 크게(배율 3) 전체 OCR · 칸마다 이상한 낱말이 줄면 바꿈(원본 글이 없어 검증 안 됨 → how 에 ocr 를 줄 때만)
- AI(VLM) ← how 에 "ai" 를 줄 때만(유료 · 승인) — 스캔 읽기(scan_read)를 규칙 · OCR 뒤에도 남은 문제 쪽에만 · 기본(rules)은 안 씀
워드 · PPT: 워드 번호를 원본 번호 정의로 다시 셈(docx_numbers · P23) · SmartArt 글(smartart · P22) · 엑셀: 글상자 글(xlsx_textbox · P25) — 위 감지 · 복구는 PDF 만.
문턱 LOSS 0.9 · ODD 0.3 은 가정(결과 전 고정). 바꾼 것은 전 · 후 · 까닭 · 점수를 changes(step 「복구」) · 요약은 meta 의 repair.
"""

import re
import tempfile
from collections import Counter
from pathlib import Path

from docling_core.types.doc import BoundingBox, DocItemLabel, ProvenanceItem, TableItem

import docx_numbers
import picture_read
import quality
import smartart
import xlsx_textbox
from source_map import doc_items
from metrics import item_text

LOSS, ODD, MIN_LINE, SCALE = 0.9, 0.3, 3, 3.0


def score(have: str, want: str) -> float:
    return quality.recall(quality.alnum(have), quality.alnum(want)) or 0.0


def odd_share(text: str) -> float:
    """이상한 낱말 몫 — 글자와 숫자가 한 낱말에 섞임(l0an) · 홑글자 · 깨진 글자 · 기호 덩어리"""
    words = text.split()
    if not words:
        return 0.0
    bad = [w for w in words if "�" in w or re.search(r"[^\w\s]{3,}", w) or (len(w) == 1 and w.isalpha())
           or (re.search(r"[^\W\d_]", w) and re.search(r"\d", w) and not re.fullmatch(r"\d+[^\W\d_]{1,3}|[^\W\d_]+\d{1,2}", w))]
    return len(bad) / len(words)


def layer(pdf: Path) -> list[str]:
    import pypdfium2
    doc = pypdfium2.PdfDocument(pdf)
    try:
        return [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    finally:
        doc.close()


def boxed(pdf: Path, page: int, bbox) -> str:
    """쪽 안 상자(PDF 좌표 · 아래 왼쪽 원점) 속 글자층 글"""
    import pypdfium2
    doc = pypdfium2.PdfDocument(pdf)
    try:
        b = bbox.to_bottom_left_origin(doc[page - 1].get_height())
        return doc[page - 1].get_textpage().get_text_bounded(left=b.l, bottom=b.b, right=b.r, top=b.t)
    finally:
        doc.close()


REPAIRED = "PDF 글자층(복구)"  # 그림 속 글을 글자층에서 되살린 그림의 created_by


def page_items(doc, page: int) -> list:
    """그 쪽 요소 — 그림 안 글(그림의 자식)까지(Docling 이 이미 뽑은 글을 「누락」으로 잘못 잡지 않게)"""
    return [it for it in quality.all_items(doc) if any(p.page_no == page for p in getattr(it, "prov", []))]


def text_of(it) -> str:
    """원본과 대 볼 요소 글 — 그림은 원본 글(글자층 복구 · Docling 그림 속 글)인 설명만(AI 설명은 원본 글이 아니라 셈에서 뺌)"""
    meta = getattr(it, "meta", None)
    if meta is not None and getattr(meta, "description", None) and meta.description.created_by in (REPAIRED, picture_read.INNER_TEXT):
        return meta.description.text
    return item_text(it) or ""


def page_text(doc, page: int) -> str:
    return " ".join(text_of(it) for it in page_items(doc, page))


def detect(doc, pdf: Path) -> list[dict]:
    """문제 목록 [{kind, page, ref, score, why}] — PDF 만(다른 형식은 원본 글을 따로 읽는 길이 없어 빈 목록)"""
    if pdf.suffix.lower() != ".pdf":
        return []
    pages, out = layer(pdf), []
    for n, want in enumerate(pages, 1):
        have = page_text(doc, n)
        if len(want.strip()) >= quality.SCAN_CHARS and (s := score(have, want)) < LOSS:
            out.append({"kind": "글 누락", "page": n, "score": round(s, 3), "why": f"글자층 글자의 {s:.0%} 만 남음"})
        if len(want.strip()) < quality.SCAN_CHARS and (s := odd_share(have)) >= ODD:
            out.append({"kind": "OCR 의심", "page": n, "score": round(s, 3), "why": f"이상한 낱말 {s:.0%}"})
    for t in doc.tables:
        if t.prov and len((want := boxed(pdf, t.prov[0].page_no, t.prov[0].bbox)).strip()) >= quality.SCAN_CHARS:
            if (s := score(" ".join(c.text for c in t.data.table_cells), want)) < LOSS:
                out.append({"kind": "표 글 누락", "page": t.prov[0].page_no, "ref": t.self_ref, "score": round(s, 3), "why": f"표 자리 글자의 {s:.0%} 만 칸에"})
    for pic in doc.pictures:
        if pic.prov and not (pic.meta and pic.meta.description) and not picture_read.inner_text(doc, pic):
            if len(boxed(pdf, pic.prov[0].page_no, pic.prov[0].bbox).strip()) >= quality.SCAN_CHARS:
                out.append({"kind": "그림 속 글 누락", "page": pic.prov[0].page_no, "ref": pic.self_ref, "score": 0.0, "why": "그림 자리에 글자층 글이 있는데 그림 글이 없음"})
    out += [{"kind": "빈 수식", "page": t.prov[0].page_no if t.prov else None, "ref": t.self_ref, "score": 0.0, "why": "수식 글이 비었음"}
            for t in doc.texts if t.label == DocItemLabel.FORMULA and not (t.text or "").strip()]
    return out


def fix_picture(doc, pdf: Path, p: dict) -> dict | None:
    """그림 속 글 ← 그림 자리 글자층(원본 글 그대로)"""
    pic = doc.pictures[int(p["ref"].rsplit("/", 1)[1])]
    text = " ".join(boxed(pdf, p["page"], pic.prov[0].bbox).split())
    picture_read.describe(pic, text, REPAIRED)
    return {"before": "", "after": text[:300], "better": True}


def lost_lines(doc, pdf: Path, page: int) -> list[str]:
    """글자층 줄 중 낱말 절반 이상이 Docling 쪽 글에 없는 줄(MIN_LINE 낱말 이상 · 원본 줄 그대로)"""
    have = set(re.findall(r"\w+", page_text(doc, page).lower()))
    out = []
    for line in layer(pdf)[page - 1].splitlines():
        words = re.findall(r"\w+", line.lower())
        if len(words) >= MIN_LINE and sum(w in have for w in words) / len(words) < 0.5:
            out.append(" ".join(line.split()))
    return out


def fix_lost(doc, pdf: Path, p: dict) -> dict | None:
    """빠진 글자층 줄 → 그 쪽 마지막 본문 요소 뒤에 새 글 요소(기존 요소 · 번호는 그대로) · 쪽 글자 몫이 나아졌을 때만"""
    lines, items = lost_lines(doc, pdf, p["page"]), [it for it in page_items(doc, p["page"]) if it.content_layer.value == "body"]
    if not lines or not items:
        return None
    last = items[-1]
    size = last.prov[0].bbox
    prov = ProvenanceItem(page_no=p["page"], bbox=BoundingBox(l=size.l, t=size.b, r=size.r, b=size.b, coord_origin=size.coord_origin), charspan=(0, 0))
    new = doc.insert_text(sibling=last, label=DocItemLabel.TEXT, text="\n".join(lines), prov=prov)
    after = score(page_text(doc, p["page"]), layer(pdf)[p["page"] - 1])
    return {"ref": new.self_ref, "before": f"쪽 글자 {p['score']:.0%}", "after": "\n".join(lines)[:300], "better": after > p["score"], "score_after": round(after, 3),
            "placement": "쪽 끝에 붙임 — 원래 읽기 순서 · 자리는 확인 못 함(쪽은 맞음 · 상자는 마지막 요소 아래 높이 0)"}


def reconvert(pdf: Path, page: int, ocr_lang: list[str], tweak) -> object:
    """그 쪽만 잘라 Docling 다시(설정은 tweak 으로) — 쪽 번호 1 · 좌표는 원래 쪽과 같음"""
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter, PdfFormatOption

    import convert_docling
    import lang_guess
    with tempfile.TemporaryDirectory(prefix="chunking-lab-repair-") as tmp:   # 실패해도 폴더째 지움
        one = lang_guess.one_page(pdf, page - 1, Path(tmp) / "page.pdf")
        opts = convert_docling.options(one, ocr_lang)
        tweak(opts)
        return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}).convert(one).document


def iou(a, b) -> float:
    a, b = a.to_top_left_origin(10_000), b.to_top_left_origin(10_000)
    w, h = max(0.0, min(a.r, b.r) - max(a.l, b.l)), max(0.0, min(a.b, b.b) - max(a.t, b.t))
    inter = w * h
    union = a.area() + b.area() - inter
    return inter / union if union else 0.0


def fix_table(doc, pdf: Path, p: dict, ocr_lang: list[str]) -> dict | None:
    """표 ← 그 쪽만 칸 맞춤을 끄고 다시 · 같은 자리 표의 칸 글이 글자층에 더 맞으면 그 표 칸만 바꿈"""
    t = next(x for x in doc.tables if x.self_ref == p["ref"])
    new = reconvert(pdf, p["page"], ocr_lang, lambda o: setattr(o.table_structure_options, "do_cell_matching", False))
    best = max(new.tables, key=lambda x: iou(x.prov[0].bbox, t.prov[0].bbox) if x.prov else 0.0, default=None)
    if best is None or not best.prov or iou(best.prov[0].bbox, t.prov[0].bbox) < 0.5:
        return {"before": f"{p['score']:.0%}", "after": "", "better": False, "why": "다시 한 쪽에서 같은 자리 표를 못 찾음"}
    want = boxed(pdf, p["page"], t.prov[0].bbox)
    after = score(" ".join(c.text for c in best.data.table_cells), want)
    if after <= p["score"]:
        return {"before": f"{p['score']:.0%}", "after": f"{after:.0%}", "better": False, "score_after": round(after, 3)}
    before = t.export_to_markdown(doc=doc)[:300]
    t.data = best.data
    return {"before": before, "after": t.export_to_markdown(doc=doc)[:300], "better": True, "score_after": round(after, 3)}


def fix_ocr(doc, pdf: Path, p: dict, ocr_lang: list[str]) -> list[dict]:
    """OCR 의심 쪽 ← 그 쪽만 배율 3 · 전체 OCR 로 다시 · 같은 자리 칸마다 이상한 낱말이 줄 때만 글을 바꿈"""
    def tweak(o):
        o.images_scale = SCALE
        o.ocr_options.force_full_page_ocr = True  # 이 판(docling 2.152)에서 쓰는 이름 · 새 판은 mode=FULL_PAGE
    new = [it for it in doc_items(reconvert(pdf, p["page"], ocr_lang, tweak)) if getattr(it, "prov", None) and (getattr(it, "text", "") or "").strip()]
    out = []
    for it in page_items(doc, p["page"]):
        old = getattr(it, "text", None)
        if not old or isinstance(it, TableItem):
            continue
        cand = max(new, key=lambda x: iou(x.prov[0].bbox, it.prov[0].bbox), default=None)
        if cand is None or iou(cand.prov[0].bbox, it.prov[0].bbox) < 0.5 or odd_share(cand.text) >= odd_share(old):
            continue
        out.append({"ref": it.self_ref, "before": old[:300], "after": cand.text[:300], "better": True,
                    "score_after": round(odd_share(cand.text), 3), "score_before": round(odd_share(old), 3)})
        it.text = cand.text  # orig(처음 OCR 글)는 그대로 둠 — 전 · 후는 changes 에
    return out


HOWS = ("none", "rules", "rules+ocr", "rules+ocr+ai")
# rules = 원본 글자층과 대 봐서 나아졌을 때만(검증 가능 · 기본) · ocr = 스캔 쪽 OCR 다시(원본 글이 없어 「이상한 낱말」 몫으로만 판단 — 검증 안 됨 · 기본 끔)
STEP = {"그림 속 글 누락": "rules", "글 누락": "rules", "표 글 누락": "rules", "OCR 의심": "ocr"}  # 빈 수식은 복구 없음(수식 AI 는 --formulas claude)
ORDER = ["그림 속 글 누락", "표 글 누락", "OCR 의심", "빈 수식", "글 누락"]  # 그림 · 표 · 칸을 먼저 — 그 뒤 쪽 글 누락을 다시 재고 남은 줄만 더함


def attempt(doc, pdf: Path, p: dict, ocr_lang: list[str]) -> list[dict]:
    """문제 하나를 한 번 고쳐 봄 → 바꾼 것 목록(better False 면 안 바꿈)"""
    if p["kind"] == "그림 속 글 누락":
        return [fix_picture(doc, pdf, p)]
    if p["kind"] == "표 글 누락":
        return [fix_table(doc, pdf, p, ocr_lang)]
    if p["kind"] == "OCR 의심":
        return fix_ocr(doc, pdf, p, ocr_lang) or [{"before": f"{p['score']:.0%}", "after": "", "better": False, "why": "다시 한 OCR 이 나아지지 않음"}]
    if p["kind"] == "글 누락":
        now = score(page_text(doc, p["page"]), layer(pdf)[p["page"] - 1])
        if now >= LOSS:  # 앞의 그림 · 표 복구로 이미 채워짐
            return [{"before": f"{p['score']:.0%}", "after": f"{now:.0%}", "better": True, "score_after": round(now, 3), "why": "앞 복구(그림 · 표)로 채워짐"}]
        return [fix_lost(doc, pdf, p | {"score": now})]
    return []


def run(doc, pdf: Path, ocr_lang: list[str], how: str = "rules") -> tuple[dict, list[dict]]:
    """(meta 의 repair 요약, changes 에 넣을 「복구」 줄) — how: none · rules · rules+ocr · rules+ocr+ai(유료 · 승인)"""
    if how != "none" and pdf.suffix.lower() in (".docx", ".pptx"):  # 워드 번호(Docling 이 다시 세다 틀림) · SmartArt 글(Docling 이 안 읽음)
        numbered, why = docx_numbers.fix(doc, pdf) if pdf.suffix.lower() == ".docx" else ([], None)
        changes = smartart.add(doc, pdf)
        summary = {"how": how, "note": "워드 · PPT 는 워드 번호 · SmartArt 글만", "SmartArt": len(changes), "워드 번호": len(numbered)}
        return summary | ({"워드 번호 못 읽음": why} if why else {}), numbered + changes
    if how != "none" and pdf.suffix.lower() == ".xlsx":  # 글상자 글(Docling 이 안 읽음 · P25)
        changes = xlsx_textbox.add(doc, pdf)
        return {"how": how, "note": "엑셀은 글상자 글만", "글상자": len(changes)}, changes
    if how == "none" or pdf.suffix.lower() != ".pdf":
        return {"how": how, "note": "PDF 만 감지 · 복구" if how != "none" else "끔"}, []
    found = sorted(detect(doc, pdf), key=lambda p: ORDER.index(p["kind"]))
    whole = lambda: round(score(" ".join(page_text(doc, n) for n in range(1, len(doc.pages) + 1)), "\n".join(layer(pdf))), 4)  # noqa: E731
    tally, changes, start = {"고침": 0, "그대로": 0, "실패": 0, "복구 없음": 0}, [], whole()
    for p in found:
        if STEP.get(p["kind"]) not in how.split("+"):
            tally["복구 없음"] += 1
            continue
        try:
            got = [g for g in attempt(doc, pdf, p, ocr_lang) if g]
        except Exception as e:  # 그 자리만 그대로 두고 계속(Fallback) — 까닭은 남김
            tally["실패"] += 1
            changes.append({"step": "복구", "kind": p["kind"], "page": p["page"], "ref": p.get("ref"), "failed": f"{type(e).__name__}: {str(e)[:120]}"})
            continue
        tally["고침" if any(g["better"] for g in got) else "그대로"] += 1
        changes += [{"step": "복구", "kind": p["kind"], "page": p["page"], "ref": g.get("ref", p.get("ref")), "why": p["why"], "score_before": g.get("score_before", p["score"])}
                    | {k: v for k, v in g.items() if k in ("before", "after", "better", "score_after", "why", "placement")} for g in got]
    left = detect(doc, pdf)
    pages = sorted({p["page"] for p in left if p["kind"] == "OCR 의심"})
    if "ai" in how.split("+") and pages:  # 유료(승인 뒤) — 규칙 · OCR 로 안 된 쪽만 VLM 이 다시 읽음
        changes += ai_pages(doc, pdf, pages)
        left = detect(doc, pdf)
    return {"how": how, "found": dict(Counter(p["kind"] for p in found)), **tally, "layer_recall": [start, whole()],  # 글자층 글자가 남은 몫 전 → 뒤
            "unresolved": [f"{p['kind']} {p['page']}쪽 {p.get('ref') or ''} {p['why']}".strip() for p in left][:20],
            "ai_pages": pages if "ai" in how.split("+") else [], "ai_would_help": [] if "ai" in how.split("+") else pages,
            "chunking": "청킹 문제는 <이름>.quality.json"}, changes


def ai_pages(doc, pdf: Path, pages: list[int], ask=None) -> list[dict]:
    """OCR 의심이 남은 쪽만 스캔 읽기(scan_read · Haiku · 유료) — 칸 번호 그대로 · OCR 숫자 지킴 · 바꾼 칸은 「복구 · AI」로"""
    import pypdfium2

    import ai
    import scan_read
    src, out = pypdfium2.PdfDocument(pdf), []
    try:
        for n in pages:
            try:
                done = scan_read.read_page(doc, src, n, ask or ai.asker("스캔"))
            except Exception as e:  # 그 쪽만 그대로 — AI 실패 · 연속 실패 멈춤 · 앱 답 기다림에도 문서는 계속(R4 #8 · 쪽은 다 읽은 뒤에만 고침)
                out.append({"step": "복구", "kind": "OCR 의심", "page": n, "ai": True, "failed": f"{type(e).__name__}: {str(e)[:120]}"})
                continue
            out += [{"step": "복구", "kind": "OCR 의심", "page": n, "ai": True, "better": True} | c for c in done.get("바꾼 내용", [])]
    finally:
        src.close()
    return out
