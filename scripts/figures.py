"""그림 종류 나누기 · 종류별 처리 · 관계 기록(조각 R4) — 규칙 · 무료 · **원본 글만**(지어내지 않음).

종류: 차트 · 이미지 표 · 다이어그램 · 수식 이미지 · 스캔 이미지 · 사진 · 로고 · 장식 · 불확실 — Docling 그림 분류 칸(meta.classification)에 같은 모양으로 씀
(Docling 분류 모델 DocumentFigureClassifier-v2.5 답이 있으면 그것이 먼저 · 규칙은 보조 — figure_model.py · 조각 R4b).
재료(신호): 그림 크기 몫 · 여러 쪽 되풀이(로고) · 스캔 쪽 · 그림 속 글(Docling 자식 요소 + PDF 글자층) · 숫자 · % · 수식 기호 몫 ·
글 조각의 줄 · 칸 모양(표) · 캡션 · 앞뒤 본문 낱말(여러 언어). 신호가 둘 이상 맞으면 확신 「높음」, 하나면 「낮음」, 안 맞거나 부딪히면 「불확실」.
기록 `<이름>.figures.json`(그림마다): 종류 · 확신 · 까닭 · 원본 글(출처) · AI 설명(따로) · 캡션 · 앞뒤 본문 · 본문 언급 · 원본 그림 파일 ·
종류별 보존(차트 = 숫자 · 단위 · 축 · 범례 후보 글 / 이미지 표 = 행 · 열 · 머리 / 다이어그램 = 구성 요소와 자리 · 연결은 「원본에서 못 읽음」) · 실패 · 못 하는 것.
청크 줄은 loc.figures(그 청크의 그림 종류) · 두 층 단위는 figures(종류) — 방식 고르기 · 청크 글은 안 바꿈(종류별 글 바꾸기는 --figures typed · 후보).
"""

import json
import re
from collections import Counter
from pathlib import Path

from docling_core.types.doc.items.picture.meta import PictureClassificationMetaField, PictureClassificationPrediction

import figure_model
import figure_typed
import picture_read
from figure_typed import down

BY = "규칙(figures.py)"
WORDS = {  # 캡션 · 앞뒤 본문에서 종류를 알리는 낱말(영 · 서 · 한) — 「Figure」 「그림」 은 모든 그림에 쓰여 뺌
    "차트": r"chart|graph|plot|histogram|gr[aá]fic[ao]|그래프|차트|추이",
    "이미지 표": r"\btable\b|\btabla\b|\bcuadro\b|표\s*[0-9]",
    "다이어그램": r"diagram|diagrama|flow|flujo|organigram|esquema|schema|architecture|구조도|흐름도|개념도|모식도|체계도",
    "수식 이미지": r"equation|ecuaci[oó]n|f[oó]rmula|수식|공식",
    "사진": r"\bphoto|\bfoto|fotograf|사진|전경",
}
MATH = set("=+−-×÷∑∫√≤≥^_±∞∂∆πθλμσ()")
UNITS = re.compile(r"%|\$|€|£|₩|MW[h]?|GW[h]?|kW[h]?|km|kg|°C|억|만|천|원|USD|MXN|GBP", re.IGNORECASE)


def original_text(doc, pic, layer: str) -> tuple[str, str]:
    """(그림 속 원본 글, 출처) — Docling 자식 요소가 먼저, 없으면 그림 자리 PDF 글자층"""
    inner = picture_read.inner_text(doc, pic)
    if inner:
        return inner, "Docling 그림 속 글"
    return (" ".join(layer.split()), "PDF 글자층") if layer.strip() else ("", "없음")


def grid(doc, pic) -> dict:
    """그림 속 글 조각의 줄 · 칸 모양 — 줄(가운데 높이가 비슷한 조각) 수 · 줄당 칸 · 채움 몫"""
    boxes = [t.prov[0].bbox for t, _ in doc.iterate_items(root=pic, traverse_pictures=True) if t is not pic and getattr(t, "prov", None)]
    if len(boxes) < 4:
        return {"rows": 0, "cols": 0, "fill": 0.0}
    tol = max(2.0, sorted(abs(b.t - b.b) for b in boxes)[len(boxes) // 2] * 0.6)
    rows: list[list] = []
    for b in sorted(boxes, key=down):
        mid = down(b)
        if rows and abs(rows[-1][0] - mid) <= tol:
            rows[-1][1].append(b)
        else:
            rows.append([mid, [b]])
    cols = max(len(r[1]) for r in rows)
    return {"rows": len(rows), "cols": cols, "fill": round(len(boxes) / (len(rows) * cols), 2)}


def signals(doc, pic, layer: str, repeats: Counter, scan_pages: set) -> dict:
    page = pic.prov[0].page_no if pic.prov else None
    size = doc.pages[page].size if page and page in doc.pages else None
    b = pic.prov[0].bbox if pic.prov else None
    area = round(abs((b.r - b.l) * (b.t - b.b)) / (size.width * size.height), 3) if b and size else None
    text, source = original_text(doc, pic, layer)
    tokens = text.split()
    nums = [t for t in tokens if re.fullmatch(r"[-+]?[0-9][0-9.,]*%?", t)]
    near = " ".join([pic.caption_text(doc)] + [x["text"] for x in neighbours(doc, pic)])
    return {"page": page, "area": area, "repeated": repeats.get(shape(pic), 0), "scan_page": page in scan_pages,
            "text": text, "source": source, "words": len(tokens), "numbers": len(nums), "num_share": round(len(nums) / len(tokens), 2) if tokens else 0.0,
            "math_share": round(sum(ch in MATH for ch in text) / len(text), 2) if text else 0.0, "units": sorted(set(UNITS.findall(text))),
            "grid": grid(doc, pic), "hints": [k for k, rx in WORDS.items() if re.search(rx, near, re.IGNORECASE)]}


def shape(pic) -> tuple | None:
    b = pic.prov[0].bbox if pic.prov else None
    return (round(b.r - b.l), round(abs(b.t - b.b))) if b else None


def classify(s: dict) -> tuple[str, str, list[str]]:
    """(종류, 확신 높음 · 낮음, 까닭) — 순서: 스캔 · 로고 · 장식 → 구조 신호(표 · 수식 · 차트 · 다이어그램) → 사진 → 불확실"""
    g, hints, why = s["grid"], set(s["hints"]), []
    if s["scan_page"] and (s["area"] or 0) >= 0.8:
        return "스캔 이미지", "높음", ["스캔 쪽(글자층 없음) · 쪽의 80% 이상을 덮음"]
    if s["repeated"] >= 3:
        return "로고", "높음", [f"같은 크기 그림이 {s['repeated']}쪽에 되풀이(머리말 · 꼬리말 그림)"]
    if s["area"] is not None and s["area"] < 0.01 and s["words"] <= 3:
        return "장식", "낮음", ["쪽의 1% 미만 · 글 3낱말 이하"]
    votes = Counter()
    pct = s["text"].count("%")
    if pct >= 3:  # 몫 값(원 · 막대 차트 이름표 「Patents 8%」) — 격자처럼 보여도 차트 쪽(2206.01062 그림 2)
        votes["차트"] += 1
        why.append(f"% 값 {pct}개")
    tabular = g["rows"] >= 3 and g["fill"] >= 0.6 and (g["cols"] >= 3 or (g["cols"] == 2 and s["num_share"] >= 0.3))  # 이름표 두 줄 배치(흐름도)는 표 아님
    if tabular and pct < 3:
        votes["이미지 표"] += 1
        why.append(f"글 조각이 {g['rows']}줄 × {g['cols']}칸 격자(채움 {g['fill']:.0%})")
    if s["math_share"] >= 0.15 and s["words"] <= 30:
        votes["수식 이미지"] += 1
        why.append(f"수식 기호 {s['math_share']:.0%}")
    if s["numbers"] >= 4 and s["num_share"] >= 0.3 and votes["이미지 표"] == 0 and pct < 3:
        votes["차트"] += 1
        why.append(f"숫자 {s['numbers']}개({s['num_share']:.0%}) — 축 눈금 · 값 후보")
    if 5 <= s["words"] <= 150 and s["num_share"] < 0.2 and not votes:  # 짧은 이름표 — 수백 낱말은 문서 쪽 그림 · 화면 갈무리(다이어그램 아님)
        votes["다이어그램"] += 1
        why.append(f"짧은 이름표 {s['words']}낱말 · 숫자 적음")
    for h in hints:
        votes[h] += 1
        why.append(f"캡션 · 앞뒤 글에 「{h}」 낱말")
    if not votes and s["words"] == 0 and (s["area"] or 0) >= 0.1:
        return "사진", "낮음", ["글 없는 큰 그림 — 사진일 가능성(그림 자체는 안 봄)"]
    if not votes:
        return "불확실", "낮음", ["신호 없음"]
    (top, n), *rest = votes.most_common()
    if rest and rest[0][1] == n:
        return "불확실", "낮음", why + [f"신호가 부딪힘({top} · {rest[0][0]})"]
    return top, "높음" if n >= 2 else "낮음", why


def neighbours(doc, pic) -> list[dict]:
    """같은 쪽 바로 앞 · 뒤 본문 요소(그림 자식 · 캡션 빼고)"""
    page = pic.prov[0].page_no if pic.prov else None
    order = [it for it, _ in doc.iterate_items() if getattr(it, "prov", None) and it.prov[0].page_no == page]
    if pic not in order:
        return []
    i, caps = order.index(pic), {c.cref for c in pic.captions}
    near = [order[k] for k in (i - 1, i + 1) if 0 <= k < len(order) and order[k].self_ref not in caps and getattr(order[k], "text", None)]
    return [{"ref": it.self_ref, "text": it.text[:200]} for it in near]


def mentions(doc, pic) -> list[str]:
    """본문에서 이 그림의 캡션 번호(Figure 3 · Fig. 3 · Figura 3 · Gráfica 3 · 그림 3 · 표 3)를 부르는 요소"""
    m = re.search(r"(figure|fig\.|figura|gr[aá]fica|cuadro|table|tabla|그림|표)\s*([0-9]+)", pic.caption_text(doc) or "", re.IGNORECASE)
    if not m:
        return []
    rx = re.compile(rf"{re.escape(m.group(1))}\s*{m.group(2)}\b", re.IGNORECASE)
    return [t.self_ref for t in doc.texts if t.self_ref not in {c.cref for c in pic.captions} and rx.search(t.text or "")][:10]


def ai_part(pic) -> dict | None:
    """AI 가 쓴 설명(원본 글과 따로) — 그림 속 글 · 글자층 복구로 채운 것은 AI 가 아님"""
    import repair
    d = pic.meta.description if pic.meta and pic.meta.description else None
    if d is None or d.created_by in (picture_read.INNER_TEXT, repair.REPAIRED):
        return None
    return {"text": d.text, "model": d.created_by}


def save_image(doc, pic, folder: Path, n: int, pdf) -> str | None:
    """원본 그림 조각 PNG(쪽을 다시 그려 자름 · PDF 아니면 Docling 그림) — AI 설명과 따로 · 못 하면 None"""
    try:
        if pdf is not None and pic.prov:
            page = pic.prov[0].page_no
            b = pic.prov[0].bbox.to_top_left_origin(doc.pages[page].size.height)
            img = pdf[page - 1].render(scale=2).to_pil().crop(tuple(max(0, v * 2) for v in (b.l, b.t, b.r, b.b)))
        else:
            img = pic.get_image(doc)
        if img is None:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        picture_read.on_white(img).save(folder / f"{n}.png")
        return f"{folder.name}/{n}.png"
    except Exception:  # 그림을 못 자르면 기록만 비움(분류 · 처리는 계속)
        return None


def run(doc, path: Path, out: Path, stem: str, how: str = "record") -> dict:
    """분류 · 기록 · (typed 면 종류별 글 바꾸기) 한 번에 — 파이프라인은 classify_all 을 AI 설명보다 먼저, finish 를 뒤에 부름"""
    if not doc.pictures or how == "none":
        return {"pictures": len(doc.pictures), "how": how}
    return finish(doc, classify_all(doc, path, out, stem), out, stem, how)


def classify_all(doc, path: Path, out: Path, stem: str) -> list[dict]:
    """그림마다 종류(Docling 모델 먼저 · 규칙 보조 — figure_model) · 원본 글 · 관계 · 원본 그림 · meta.classification"""
    pdf = open_pdf(path)
    try:
        pages_of: dict = {}
        for q in doc.pictures:
            if q.prov:
                pages_of.setdefault(shape(q), set()).add(q.prov[0].page_no)
        repeats = Counter({k: len(v) for k, v in pages_of.items()})  # 같은 크기 그림이 나온 쪽 수
        scans = {n for n, t in enumerate(page_layer(pdf), 1) if len(t.strip()) < 20} if pdf is not None else set()
        records = []
        for n, pic in enumerate(doc.pictures):
            s = signals(doc, pic, boxed_text(path, pic) if pdf is not None else "", repeats, scans)
            rule, model = classify(s), figure_model.answer(pic)
            kind, sure, why, basis = figure_model.combine(model, rule)
            set_class(pic, kind, sure)
            records.append({"ref": pic.self_ref, "page": s["page"], "type": kind, "confidence": sure, "why": why,
                            "classification": {"basis": basis, "model": model, "rules": {"type": rule[0], "confidence": rule[1], "why": rule[2]}},
                            "original_text": {"text": s["text"][:4000], "source": s["source"]}, "ai_description": None,
                            "caption": {"refs": [c.cref for c in pic.captions], "text": pic.caption_text(doc)}, "near": neighbours(doc, pic),
                            "mentions": mentions(doc, pic), "keep": figure_typed.keep(kind, s, doc, pic), "image": save_image(doc, pic, out / f"{stem}.figures", n, pdf),
                            "signals": {k: v for k, v in s.items() if k not in ("text",)}})
    finally:
        if pdf is not None:
            pdf.close()
    return records


def finish(doc, records: list[dict], out: Path, stem: str, how: str = "record") -> dict:
    """AI 설명(있으면 · 원본 글과 따로) 채우기 · typed · figures.json 쓰기 → 요약(meta 의 figures)"""
    pics = {p.self_ref: p for p in doc.pictures}
    for r in records:
        r["ai_description"] = ai_part(pics[r["ref"]])
    if how == "typed":
        figure_typed.apply_typed(doc, records)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.figures.json").write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"pictures": len(records), "how": how, "types": dict(Counter(r["type"] for r in records)),
            "low_confidence": sum(r["confidence"] == "낮음" for r in records), "file": f"{stem}.figures.json", "by": BY,
            "basis": dict(Counter(r["classification"]["basis"].split("(")[0] for r in records))}


COMPLEX = {"차트", "이미지 표", "다이어그램", "수식 이미지", "불확실"}


def needs_vlm(records: list[dict]) -> set[str]:
    """--pictures claude-selective: 복잡한 종류이거나 확신이 낮은 그림만 AI 설명(로고 · 장식 · 스캔 이미지 · 사진이 「높음」이면 뺌)"""
    return {r["ref"] for r in records if r["type"] in COMPLEX or r["confidence"] == "낮음"}


def set_class(pic, kind: str, sure: str) -> None:
    """Docling 그림 분류 칸에 같은 모양으로(이미 Docling 모델 답이 있으면 그 뒤에 덧붙임)"""
    from docling_core.types.doc.items.picture.meta import PictureMeta
    pred = PictureClassificationPrediction(class_name=kind, confidence=0.9 if sure == "높음" else 0.5, created_by=BY)
    pic.meta = pic.meta or PictureMeta()
    old = pic.meta.classification.predictions if pic.meta.classification else []
    pic.meta.classification = PictureClassificationMetaField(predictions=[p for p in old if p.created_by != BY] + [pred])


def kind_of(pic) -> tuple[str, str] | None:
    """(종류, 확신) — 우리 규칙이 붙인 것"""
    c = pic.meta.classification if pic.meta and pic.meta.classification else None
    p = next((x for x in (c.predictions if c else []) if x.created_by == BY), None)
    return (p.class_name, "높음" if p.confidence >= 0.9 else "낮음") if p else None


def open_pdf(path: Path):
    if path.suffix.lower() != ".pdf":
        return None
    import pypdfium2
    return pypdfium2.PdfDocument(path)


def page_layer(pdf) -> list[str]:
    return [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]


def boxed_text(path: Path, pic) -> str:
    import repair
    return repair.boxed(path, pic.prov[0].page_no, pic.prov[0].bbox) if pic.prov else ""
