import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import picture_read as pr  # noqa: E402


class Pic:
    def __init__(self, ref, caption=""):
        self.self_ref, self.caption, self.meta, self.prov = ref, caption, None, []

    def caption_text(self, doc):
        return self.caption


def test_question_has_orientation_line_language_and_caption():
    q = pr.question("iso:ko", "그림 1. 매출")
    assert q.startswith("On the first line write exactly ORIENTATION") and "written in Korean" in q and '"그림 1. 매출"' in q
    assert "written in" not in pr.question(None, "")


def test_refusal_empty_and_errors_are_not_written_but_counted():
    pics = [Pic("#/pictures/0"), Pic("#/pictures/1"), Pic("#/pictures/2"), Pic("#/pictures/3")]
    answers = {0: "ORIENTATION: upright\nA bar chart.", 1: "(거절: bio)", 2: "", 3: RuntimeError("down")}

    def ask(image, q):
        a = answers[image.info["n"]]
        if isinstance(a, Exception):
            raise a
        return a
    jobs = []
    for i, p in enumerate(pics):
        img = Image.new("RGB", (80, 80))
        img.info["n"] = i
        jobs.append((p, img))
    n = pr.apply(None, jobs, ask, "iso:en")
    assert pics[0].meta.description.text == "A bar chart." and all(p.meta is None for p in pics[1:])
    assert (n["설명함"], n["실패"], len(n["오류"])) == (1, 3, 3)


def test_rotated_picture_is_turned_and_counted():
    pic = Pic("#/pictures/0")
    img = Image.new("RGB", (80, 40), "white")
    img.putpixel((0, 0), (255, 0, 0))  # 빨간 점이 왼쪽 위에 있어야 똑바름(가짜 모델의 규칙 — 네 방향 중 하나만 「예」)

    def ask(image, q):
        upright = image.getpixel((0, 0)) == (255, 0, 0)
        if q.startswith("Is this image upright"):
            return "yes" if upright else "no"
        return f"ORIENTATION: {'upright' if upright else 'rotated'}\nwide chart"
    n = pr.apply(None, [(pic, img.rotate(90, expand=True))], ask, None)
    assert n["세움"] == 1 and pic.meta.description.text == "wide chart"


def test_small_pictures_without_page_are_skipped():
    class Doc:
        pictures = []

    class P(Pic):
        def __init__(self, size):
            super().__init__("#/pictures/x")
            self.size = size

        def get_image(self, doc):
            return Image.new("RGBA", self.size)
    Doc.pictures = [P((40, 40)), P((300, 200))]
    jobs, small, missing = pr.crops(Doc(), None)
    assert small == 1 and missing == 0 and jobs[0][1].mode == "RGB"


def _doc_with_pictures():
    from docling_core.types.doc import DocItemLabel, DoclingDocument
    d = DoclingDocument(name="t")
    for i in range(2):
        pic = d.add_picture()
        cap = d.add_text(label=DocItemLabel.CAPTION, text=f"Figure {i}: sales", parent=pic)
        pic.captions.append(cap.get_ref())
        d.add_text(label=DocItemLabel.TEXT, text="2023", parent=pic)
        d.add_text(label=DocItemLabel.TEXT, text="Revenue", parent=pic)
    d.add_picture()  # 속 글 없는 그림
    return d


def test_inner_text_fills_only_pictures_without_description_and_skips_captions():
    from docling_core.types.doc.common.meta import DescriptionMetaField
    from docling_core.types.doc.items.picture.meta import PictureMeta
    d = _doc_with_pictures()
    d.pictures[0].meta = PictureMeta(description=DescriptionMetaField(text="A bar chart of revenue."))
    assert pr.fill_inner_text(d) == 1
    assert d.pictures[0].meta.description.text == "A bar chart of revenue."  # 설명 있는 그림은 그대로
    assert d.pictures[1].meta.description.text == "2023\nRevenue"  # 캡션은 빠짐(Docling 이 따로 냄)
    assert d.pictures[2].meta is None


def test_filled_inner_text_reaches_text_chunkers_once():
    import source_map
    d = _doc_with_pictures()
    pr.fill_inner_text(d)
    text, _ = source_map.source_text(d)
    assert text.count("Revenue") == 2 and text.count("Figure 0: sales") == 1


def test_inner_text_follows_a_description_that_misses_it():
    from docling_core.types.doc import DocItemLabel, DoclingDocument
    from docling_core.types.doc.common.meta import DescriptionMetaField
    from docling_core.types.doc.items.picture.meta import PictureMeta
    import source_map
    d = DoclingDocument(name="t")
    rows = ["감색소 사용기준 개정 캡슐류 피막제 목적에 한하여 사용", "마리골드색소 아래의 식품에 사용하여서는 아니 된다"] * 2
    for desc in ("A two-panel Korean regulatory comparison table.", " ".join(rows)):   # 다른 말 설명 · 원본을 다 담은 설명
        pic = d.add_picture()
        for r in rows:
            d.add_text(label=DocItemLabel.TEXT, text=r, parent=pic)
        pic.meta = PictureMeta(description=DescriptionMetaField(text=desc, created_by="claude-haiku-5-5"))
    text, spans = source_map.source_text(d)
    first, second = (text[s:e] for s, e, _ in spans)
    assert first.startswith("A two-panel") and "마리골드색소" in first                                  # 설명이 원본을 못 담음 → 원본 글을 뒤에
    assert second == " ".join(rows)                                                                 # 담았으면 그대로(P6)
    assert d.pictures[0].meta.description.text == "A two-panel Korean regulatory comparison table."  # 설명 자체는 안 바뀜(figures.json · typed)


def test_transparent_picture_goes_on_white_not_black():
    from picture_read import on_white
    img = Image.new("RGBA", (4, 2), (0, 0, 0, 0))          # 투명 칸(색 값은 검정 — 그냥 RGB 로 바꾸면 검게 남음)
    img.putpixel((0, 0), (0, 0, 0, 255))                   # 검은 글씨 한 점
    out = on_white(img)
    assert out.mode == "RGB" and out.getpixel((3, 1)) == (255, 255, 255) and out.getpixel((0, 0)) == (0, 0, 0)
    p = Image.new("P", (2, 1)); p.putpalette([0, 0, 0, 255, 0, 0]); p.info["transparency"] = 0   # 팔레트 PNG 투명
    assert on_white(p).getpixel((0, 0)) == (255, 255, 255)
    assert on_white(Image.new("RGB", (1, 1), (9, 9, 9))).getpixel((0, 0)) == (9, 9, 9)       # 투명 없는 그림은 그대로


def test_office_chart_numbers_reach_the_text():
    from docling_core.types.doc import TableCell, TableData
    from docling_core.types.doc.items.picture.meta import PictureMeta, TabularChartMetaField
    from docling_core.types.doc import DoclingDocument
    import source_map
    d = DoclingDocument(name="t")
    cells = [TableCell(text=t, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c, end_col_offset_idx=c + 1)
             for r, row in enumerate([["", "NI"], ["JM17", "58.6"]]) for c, t in enumerate(row)]
    d.add_picture().meta = PictureMeta(tabular_chart=TabularChartMetaField(chart_data=TableData(num_rows=2, num_cols=2, table_cells=cells)))
    text, _ = source_map.source_text(d)
    assert "JM17" in text and "58.6" in text                                   # 설명 없어도 차트 숫자표가 글로
    assert source_map.picture_text(d, d.pictures[0], "JM17 NI 58.6") == "JM17 NI 58.6"  # 설명이 이미 담으면 안 붙임


def test_smartart_text_in_connection_order_and_inserted_once(monkeypatch):
    from docling_core.types.doc import DocItemLabel, DoclingDocument
    import smartart
    xml = b'''<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst>
      <dgm:pt modelId="d" type="doc"/><dgm:pt modelId="b"><dgm:t><a:p><a:r><a:t>Second</a:t></a:r></a:p></dgm:t></dgm:pt>
      <dgm:pt modelId="a"><dgm:t><a:p><a:r><a:t>First</a:t></a:r></a:p></dgm:t></dgm:pt>
      <dgm:pt modelId="t" type="parTrans"><dgm:t><a:p><a:r><a:t>skip</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst>
      <dgm:cxnLst><dgm:cxn srcId="d" destId="b" srcOrd="1"/><dgm:cxn srcId="d" destId="a" srcOrd="0"/></dgm:cxnLst></dgm:dataModel>'''
    assert smartart.nodes(xml) == ["First", "Second"]                          # 만든 순서가 아니라 연결 순서 · 연결선 글 뺌
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="Criteria below.")
    d.add_text(label=DocItemLabel.TEXT, text="Next paragraph.")
    monkeypatch.setattr(smartart, "found", lambda p: [{"after": "Criteria below.", "text": "First\nSecond"}, {"after": "x", "text": "Next paragraph."}])
    changes = smartart.add(d, None)
    assert [t.text for t in d.texts] == ["Criteria below.", "Next paragraph.", "First\nSecond"]
    assert [i.text for i, _ in d.iterate_items()] == ["Criteria below.", "First\nSecond", "Next paragraph."]  # 앞 문단 바로 뒤 · 요소 번호는 끝에
    assert len(changes) == 1                                                    # 이미 있는 글은 안 넣음


def test_excel_textbox_text_goes_to_its_sheet_once(tmp_path):
    import zipfile
    from docling_core.types.doc import DocItemLabel, DoclingDocument, GroupLabel
    import xlsx_textbox
    rel = lambda rid, t: f'<Relationship Id="{rid}" Target="{t}" Type="x"/>'  # noqa: E731
    parts = {
        "xl/workbook.xml": '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                           '<sheet name="Data" r:id="rId1"/><sheet name="Notes" r:id="rId2"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rel("rId1", "worksheets/sheet1.xml")}{rel("rId2", "worksheets/sheet2.xml")}</Relationships>',
        "xl/worksheets/sheet1.xml": "<worksheet/>", "xl/worksheets/sheet2.xml": "<worksheet/>",
        "xl/worksheets/_rels/sheet2.xml.rels": f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rel("rId1", "../drawings/drawing1.xml")}</Relationships>',
        "xl/drawings/drawing1.xml": '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                                    '<xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:row>14</xdr:row></xdr:from><xdr:to><xdr:col>11</xdr:col><xdr:row>30</xdr:row></xdr:to>'
                                    '<xdr:grpSp><xdr:sp><xdr:txBody><a:p><a:r><a:t>Rates widened.</a:t></a:r></a:p><a:p><a:r><a:t>Main factor: rents</a:t></a:r></a:p></xdr:txBody></xdr:sp></xdr:grpSp></xdr:twoCellAnchor>'
                                    '<xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:row>0</xdr:row></xdr:from><xdr:to><xdr:col>1</xdr:col><xdr:row>1</xdr:row></xdr:to>'
                                    '<xdr:sp><xdr:txBody><a:p><a:r><a:t>Already here</a:t></a:r></a:p></xdr:txBody></xdr:sp></xdr:twoCellAnchor></xdr:wsDr>'}
    f = tmp_path / "t.xlsx"
    with zipfile.ZipFile(f, "w") as z:
        for k, v in parts.items():
            z.writestr(k, v)
    assert [(d["sheet"], d["box"]) for d in xlsx_textbox.found(f)] == [("Notes", [0, 14, 12, 31]), ("Notes", [0, 0, 2, 2])]
    d = DoclingDocument(name="t")
    for name in ("Notes", "Data"):                                              # 시트 끝이 문서 끝과 다르게
        g = d.add_group(label=GroupLabel.SHEET, name=name)
        d.add_text(label=DocItemLabel.TEXT, text=f"{name} cell" if name == "Data" else "Already here", parent=g)
    changes = xlsx_textbox.add(d, f)
    assert len(changes) == 1                                                    # 이미 있는 글상자 글은 안 넣음
    assert [i.text for i, _ in d.iterate_items()] == ["Already here", "Rates widened.\nMain factor: rents", "Data cell"]  # 묶은 도형 글 · 그 시트 끝
