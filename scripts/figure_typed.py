"""그림 종류별 보존 · 바꾸기(조각 R4 · figures.py 에서 떼어 냄 — 파일 300줄 상한). 원본 글만 — 없는 것은 「못 읽음」."""
import re

import picture_read


def down(b) -> float:
    """위에서 아래로 커지는 가운데 높이 — PDF(아래 왼쪽 원점)와 다른 형식(위 왼쪽 원점) 모두"""
    mid = (b.t + b.b) / 2
    return -mid if b.coord_origin.value == "BOTTOMLEFT" else mid


def keep(kind: str, s: dict, doc, pic) -> dict:
    """종류별로 원본에서 보존할 것 — 없는 것은 「못 읽음」으로 적음(지어내지 않음)"""
    if kind == "차트":
        lines = [x for x in s["text"].split("\n") if x.strip()]
        return {"numbers": [t for t in s["text"].split() if re.fullmatch(r"[-+]?[0-9][0-9.,]*%?", t)][:200], "units": s["units"],
                "labels": [x for x in lines if not re.fullmatch(r"[-+0-9.,% ]+", x)][:50],
                "cannot": "축 · 범례의 역할(어느 글이 축 제목인지)과 값 ↔ 막대 대응은 원본에서 못 읽음 — VLM(유료) 대상"}
    if kind == "이미지 표":
        return {"grid": s["grid"], "rows": table_rows(doc, pic), "header": "첫 줄을 머리로 봄(가정)"}
    if kind == "다이어그램":
        return {"components": [{"text": t.text, "bbox": list(t.prov[0].bbox.as_tuple())} for t, _ in doc.iterate_items(root=pic, traverse_pictures=True)
                               if t is not pic and getattr(t, "prov", None) and (t.text or "").strip()][:100],
                "cannot": "화살표 · 선(연결 관계)은 글이 아니라 원본에서 못 읽음 — VLM(유료) 대상"}
    return {}


def table_rows(doc, pic) -> list[list[str]]:
    """그림 속 글 조각을 줄(높이) · 칸(왼쪽부터)으로 — 행 · 열 · 머리 관계 보존(원본 OCR 글 그대로)"""
    items = [t for t, _ in doc.iterate_items(root=pic, traverse_pictures=True) if t is not pic and getattr(t, "prov", None) and (t.text or "").strip()]
    rows: list[list] = []
    for t in sorted(items, key=lambda t: down(t.prov[0].bbox)):
        mid, h = down(t.prov[0].bbox), abs(t.prov[0].bbox.t - t.prov[0].bbox.b)
        if rows and abs(rows[-1][0] - mid) <= max(2.0, h * 0.6):
            rows[-1][1].append(t)
        else:
            rows.append([mid, [t]])
    return [[t.text for t in sorted(r[1], key=lambda t: t.prov[0].bbox.l)] for r in rows]


def apply_typed(doc, records: list[dict]) -> None:
    """--figures typed(후보 · 기본 끔): 원본 글만으로 그림 자리 글을 종류에 맞게 — 이미지 표 = Markdown 표(같은 낱말 · 행 · 열) ·
    차트 = AI 설명 뒤에 원본 숫자 · 단위 · 이름표 · 다이어그램 = 구성 요소 줄. AI 설명이 없으면 원본 글만"""
    from docling_core.types.doc.common.meta import DescriptionMetaField
    from docling_core.types.doc.items.picture.meta import PictureMeta
    pics = {p.self_ref: p for p in doc.pictures}
    for r in records:
        pic, k = pics[r["ref"]], r["keep"]
        if r["confidence"] != "높음" or not k:
            continue
        if r["type"] == "이미지 표" and k.get("rows"):
            width = max(len(x) for x in k["rows"])
            rows = [x + [""] * (width - len(x)) for x in k["rows"]]
            body = "\n".join("| " + " | ".join(x) + " |" for x in [rows[0], ["---"] * width] + rows[1:])
        elif r["type"] == "차트":
            body = "원본 글: " + " ".join(k["labels"] + k["numbers"])
        elif r["type"] == "다이어그램":
            body = "구성 요소: " + " · ".join(c["text"] for c in k["components"])
        else:
            continue
        ai = (r["ai_description"] or {}).get("text")
        pic.meta = pic.meta or PictureMeta()
        pic.meta.description = DescriptionMetaField(text=f"{ai}\n{body}" if ai else body, created_by=(r["ai_description"] or {}).get("model") or picture_read.INNER_TEXT)
        r["applied"] = "typed"
