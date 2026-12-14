import sys
from pathlib import Path

from docling_core.types.doc import DocItemLabel, DoclingDocument, TableCell, TableData

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import strategies as methods  # noqa: E402
import strategies_table as tables  # noqa: E402

SIZE = 128


def _bge():
    from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
    return HuggingFaceTokenizer.from_pretrained(methods.SEMANTIC_MODEL)


def _table_data(rows: list[list[str]]) -> TableData:
    cells = [TableCell(text=t, start_row_offset_idx=i, end_row_offset_idx=i + 1, start_col_offset_idx=j,
                       end_col_offset_idx=j + 1, column_header=(i == 0))
             for i, row in enumerate(rows) for j, t in enumerate(row)]
    return TableData(table_cells=cells, num_rows=len(rows), num_cols=len(rows[0]))


def _doc(n_rows: int, row_text: str = "항목 설명") -> DoclingDocument:
    doc = DoclingDocument(name="t")
    doc.add_heading(text="1. 개요")
    doc.add_text(label=DocItemLabel.TEXT, text="표 앞 문단입니다.")
    rows = [["번호", "이름", "비고"]] + [[f"R{i:03d}", f"{row_text} {i}", "메모"] for i in range(n_rows)]
    cap = doc.add_text(label=DocItemLabel.CAPTION, text="표 1. 시험 표")
    doc.add_table(data=_table_data(rows), caption=cap)
    doc.add_heading(text="2. 결론")
    doc.add_text(label=DocItemLabel.TEXT, text="표 뒤 문단입니다.")
    return doc


def _run(doc, key="table_aware", size=SIZE):
    tok = _bge()
    return methods.sized(tok, size), tables.table_sized(tok, size)[key]["run"](doc)


def _table_rows(out):
    return [r for r in out["rows"] if any(it.label.value == "table" for it in r["items"])]


def test_small_table_is_one_chunk_with_caption_and_headings():
    _, out = _run(_doc(3))
    rows = _table_rows(out)
    assert len(rows) == 1
    assert rows[0]["context"].startswith("1. 개요\n표 1. 시험 표\n| 번호 | 이름 | 비고 |")
    assert "R002" in rows[0]["text"] and rows[0]["headings"] == ["1. 개요"]


def test_big_table_splits_by_rows_with_header_each_time_and_fits_size():
    doc = _doc(60)
    tok, out = _run(doc)
    rows = _table_rows(out)
    assert len(rows) > 2
    for r in rows:
        assert r["text"].startswith("| 번호 | 이름 | 비고 |\n| --- | --- | --- |")   # 머리줄 반복
        assert r["context"].startswith("1. 개요\n표 1. 시험 표\n")                   # 제목·캡션 반복
        assert tok.count_tokens(r["context"]) <= SIZE
        assert all(line.count("|") == 4 for line in r["text"].splitlines())           # 행이 중간에서 잘리지 않음
    body = [line for r in rows for line in r["text"].splitlines()[2:]]
    assert body == [f"| R{i:03d} | 항목 설명 {i} | 메모 |" for i in range(60)]        # 빠짐·중복 없이 차례대로


def test_oversize_single_row_is_its_own_chunk_and_desc_says_so():
    doc = _doc(2, row_text="긴 설명 " * 80)
    tok, out = _run(doc)
    rows = _table_rows(out)
    assert len(rows) == 2 and all(len(r["text"].splitlines()) == 3 for r in rows)   # 머리 2줄 + 행 1개
    assert all(tok.count_tokens(r["context"]) > SIZE for r in rows)
    assert "한도보다 크면" in tables.table_sized(_bge(), SIZE)["table_aware"]["method"]["desc"]


def test_table_text_is_not_duplicated_in_text_chunks():
    _, out = _run(_doc(3))
    others = [r for r in out["rows"] if r not in _table_rows(out)]
    assert others and all("R001" not in r["text"] and "시험 표" not in r["text"] for r in others)
    assert [r["text"] for r in others] == ["표 앞 문단입니다.", "표 뒤 문단입니다."]
    assert [r["items"][0].label.value for r in out["rows"]] == ["text", "table", "text"]   # 읽는 순서 유지


def test_table_parent_row_points_to_whole_table_and_text_to_section():
    doc = _doc(60)
    _, out = _run(doc, "table_parent")
    rows = _table_rows(out)
    parent = out["parents"][rows[0]["parent"]]
    assert {r["parent"] for r in rows} == {rows[0]["parent"]}                         # 같은 표의 묶음은 한 부모
    assert parent["text"].startswith("표 1. 시험 표\n| 번호 | 이름 | 비고 |") and "R059" in parent["text"]
    first, last = out["rows"][0], out["rows"][-1]
    assert out["parents"][first["parent"]]["text"].startswith("# 1. 개요")
    assert out["parents"][last["parent"]]["text"].startswith("# 2. 결론")


def test_applies_needs_a_table():
    assert tables.has_tables(_doc(1)) is None
    doc = DoclingDocument(name="t")
    doc.add_text(label=DocItemLabel.TEXT, text="표 없는 글")
    assert "표가 없는" in tables.has_tables(doc)


def test_text_inside_picture_does_not_break_ordering(monkeypatch):
    # 재현(2026-11-24 doc 14): 그림 안 각주 글을 Hybrid 가 청크에 담는데 순서표에 없어 KeyError.
    # 작은 시험 문서로는 Hybrid 가 그런 청크를 안 만들어서, 그런 청크를 직접 끼워 넣는다.
    doc = _doc(2)
    pic = doc.add_picture()
    note = doc.add_text(label=DocItemLabel.FOOTNOTE, text="Source: Example Agency analysis.", parent=pic)
    real = tables.docling_rows
    monkeypatch.setattr(tables, "docling_rows", lambda chunker, d: real(chunker, d) + [
        {"text": note.text, "context": note.text, "headings": [], "items": [note]}])
    rows = _run(doc)[1]["rows"]
    assert rows[-1]["text"] == "Source: Example Agency analysis."   # 그림 안 글은 문서 끝 쪽에(그림 위치) 놓인다
