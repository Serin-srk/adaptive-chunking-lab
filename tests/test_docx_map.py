"""조각 R1 — 워드 원본 본문 문단 번호 · 표 번호 · 스타일 제목과 청크 잇기(원본에 없는 위치는 만들지 않음)"""
import json
from pathlib import Path

import docx

import docx_map
import pipeline

AI_OFF = {"how_formulas": "docling", "how_pictures": "none", "how_scans": "none"}


def make(path: Path) -> Path:
    d = docx.Document()
    d.add_heading("Intro", level=1)                                     # 문단 1
    d.add_paragraph("The first paragraph of the agreement.")            # 2
    d.add_paragraph("")                                                 # 3(빈 문단도 번호를 차지)
    d.add_heading("Detail", level=2)                                    # 4
    d.add_paragraph("Same sentence here.")                              # 5
    d.add_paragraph("Same sentence here.")                              # 6(같은 글 — 앞으로만 이어 6)
    t = d.add_table(rows=2, cols=2)                                     # 표 1(문단 번호에 안 들어감)
    for (r, c), text in {(0, 0): "Item", (0, 1): "Amount", (1, 0): "Fee", (1, 1): "100"}.items():
        t.cell(r, c).text = text
    d.add_heading("Annex", level=1)                                     # 7
    d.add_paragraph("Last words.")                                      # 8
    d.save(path)
    return path


def test_original_paragraphs_tables_and_style_levels(tmp_path):
    paras, tables = docx_map.original(make(tmp_path / "a.docx"))
    assert [p["n"] for p in paras] == list(range(1, 9)) and paras[2]["text"] == ""
    assert [p["level"] for p in paras if p["level"]] == [1, 2, 1]           # Heading 1 · 2 · 1 (스타일 개요 수준)
    assert tables == ["ItemAmountFee100"]
    heads = docx_map.heading_paths(paras)
    assert heads[5] == ["Intro", "Detail"] and heads[8] == ["Annex"]


def test_links_move_forward_only_and_cover_tables(tmp_path):
    from docling.document_converter import DocumentConverter
    path = make(tmp_path / "a.docx")
    doc = DocumentConverter().convert(path).document
    got = docx_map.link(doc, path)
    by_text = {}
    for it, _ in doc.iterate_items():
        if getattr(it, "text", "") and it.self_ref in got["para"]:
            by_text.setdefault(it.text, []).append(got["para"][it.self_ref])
    assert by_text["Same sentence here."] == [5, 6]                        # 같은 글이 되풀이돼도 차례대로
    assert by_text["Intro"] == [1] and by_text["Last words."] == [8]
    assert list(got["table"].values()) == [1] and got["stats"]["headings_with_style"] == got["stats"]["headings_linked"] == 3


def test_chunks_carry_source_positions_and_nothing_invented(tmp_path):
    chunks = pipeline.run(make(tmp_path / "a.docx"), None, "fixed@256", tmp_path / "o", **AI_OFF)  # 첫 청크가 문단 1~8 을 덮는 모양(고정 256)
    rows = [json.loads(x) for x in chunks.read_text().splitlines()]
    loc = rows[0]["loc"]
    assert loc["source_paragraphs"][0] == 1 and loc["source_paragraphs"][1] == 8 and loc["source_tables"] == [1]
    assert loc["source_heading_path"] == ["Intro"] and "pages" in rows[0] and rows[0]["pages"] == []   # 워드엔 쪽이 없음 — 만들지 않음
    meta = json.loads(chunks.with_name("a.meta.json").read_text())
    assert meta["profile"]["parse"]["docx_link"]["linked"] == meta["profile"]["parse"]["docx_link"]["items"]


def test_unreadable_original_leaves_positions_empty(tmp_path):
    bad = tmp_path / "b.docx"
    bad.write_bytes(b"not a zip")
    got = docx_map.safe_link(None, bad)
    assert got["para"] == {} and "error" in got["stats"]


def test_short_fragments_take_the_paragraph_only_between_two_links_to_it():
    from types import SimpleNamespace as N
    items = [N(self_ref=r, text=t) for r, t in [("a", "Price is"), ("b", "PC"), ("c", "per unit"), ("d", "EP"), ("e", "Next part")]]
    para = {"a": 4, "c": 4, "e": 5}
    docx_map.fill_between(items, para)
    assert para["b"] == 4 and "d" not in para                              # 앞뒤가 같은 문단일 때만 · 다르면 비움


def test_text_inside_tracked_insertions_counts_as_paragraph_text(tmp_path):
    from docx.oxml import OxmlElement
    d = docx.Document()
    p = d.add_paragraph("Kept text ")
    ins = OxmlElement("w:ins")                                           # 고친 기록(삽입) 안 글 — python-docx 의 p.text 는 빠뜨림
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "inserted later"
    run.append(t)
    ins.append(run)
    p._p.append(ins)
    d.save(tmp_path / "c.docx")
    assert docx_map.original(tmp_path / "c.docx")[0][0]["text"] == "Kepttextinsertedlater"
