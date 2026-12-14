"""조각 K — 같은 글이 되풀이되는 문서에서 청크 원본 자리(at · refs)가 앞쪽 같은 글로 어긋나지 않는다(내부 기록)."""
import sys
from pathlib import Path

from docling_core.types.doc import DocItemLabel, DoclingDocument

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import mixed  # noqa: E402
import source_map  # noqa: E402
import strategies  # noqa: E402


def test_locate_takes_the_continuation_not_an_earlier_repeat():
    text = "가 나 가 나 가 나"
    # 겹침 없이 이어 자른 조각: 둘째 「가 나」 는 첫 조각 안(4)이 아니라 바로 뒤(8)
    assert source_map.locate(["가 나 가 나", "가 나"], text) == [(0, 7), (8, 11)]


def test_locate_overlap_must_run_past_the_previous_piece():
    text = "x y x y z"
    # 겹친 조각 「x y z」 는 앞 조각 안의 「x y」(0) 가 아니라 앞 조각 끝을 넘는 자리(4)
    assert source_map.locate(["x y x y", "x y z"], text) == [(0, 7), (4, 9)]


def _repeated_doc():
    doc = DoclingDocument(name="t")
    rows = [doc.add_text(label=DocItemLabel.TEXT, text="같은 줄 같은 줄") for _ in range(6)]
    return doc, rows


def test_fixed_split_rows_carry_their_exact_cut_positions():
    from docling.chunking import HybridChunker
    tok = HybridChunker().tokenizer
    doc, items = _repeated_doc()
    text, spans = source_map.source_text(doc)
    rows = strategies.langchain_sized(tok, 3)["fixed"]["run"](doc)["rows"]
    cuts = strategies.fixed_cuts(tok, 3)(text)
    assert [tuple(r["at"]) for r in rows] == cuts and [r["text"] for r in rows] == [text[s:e] for s, e in cuts]
    for r, (s, e) in zip(rows, cuts):  # 요소는 자기 자리와 겹치는 것만
        want = [it.self_ref for a, b, it in spans if a < e and b > s]
        assert [it.self_ref for it in r["items"]] == want


def test_mixed_text_parts_do_not_jump_back_into_the_previous_piece():
    text = "x y x y x y"
    parts = mixed.text_parts(text, 0, len(text), lambda t: ["x y x y", "x y"])
    assert [p["at"] for p in parts] == [(0, 7), (8, 11)]


def test_recursive_positions_are_exact_even_inside_repeated_runs():
    from docling.chunking import HybridChunker
    from recursive_at import RecursiveAt, cuts_of
    tok = HybridChunker().tokenizer.tokenizer
    text = "| a | b |\n|" + "-" * 900 + "|\n| 1 | 2 |\n\n" + "같은 줄 같은 줄\n" * 40
    sp = RecursiveAt.from_huggingface_tokenizer(tok, chunk_size=32, chunk_overlap=4)
    cuts = cuts_of(sp)(text)
    assert cuts and [text[a:b] for a, b in cuts] == sp.split_text(text)   # LangChain 과 같은 조각
    assert all(b2 > b1 and a2 > a1 for (a1, b1), (a2, b2) in zip(cuts, cuts[1:]))  # 차례대로 · 되돌아가지 않음
    covered = set().union(*(range(a, b) for a, b in cuts))
    assert all(i in covered for i, ch in enumerate(text) if not ch.isspace())   # 구멍 없음


def _dash_doc():
    doc = DoclingDocument(name="t")
    for _ in range(8):
        doc.add_text(label=DocItemLabel.TEXT, text="|" + "-" * 200 + "|")
    return doc


def test_recursive_entry_and_mixed_parts_use_the_exact_positions():
    from docling.chunking import HybridChunker
    from recursive_at import RecursiveAt, Split, cuts_of
    tok = HybridChunker().tokenizer
    doc = _dash_doc()
    text, _ = source_map.source_text(doc)
    sp = RecursiveAt.from_huggingface_tokenizer(tok.tokenizer, chunk_size=32, chunk_overlap=4)
    want = cuts_of(sp)(text)
    rows = strategies.langchain_sized(tok, 32)["recursive"]["run"](doc)["rows"]
    assert [tuple(r["at"]) for r in rows] == want
    parts = mixed.text_parts(text, 0, len(text), Split(sp))
    assert [p["at"] for p in parts] == want


def test_pipeline_keeps_the_positions_the_splitter_gave():
    import pipeline
    rows = [{"text": "가 나", "at": (8, 11)}, {"text": "가 나", "at": None}]
    assert pipeline.given_at(rows, "가 나 가 나 가 나") == [(8, 11), None]          # 받은 자리(없음 포함)는 다시 찾지 않음
    assert pipeline.given_at([{"text": "가 나"}], "x 가 나") == [(2, 5)]             # 자리를 안 준 방식(Docling 청커)만 찾음


def test_continuation_beats_an_overlapping_repeat():
    # 겹침 없는 조각 둘: 둘째는 바로 뒤(4) — 앞 조각 끝에 걸친 같은 글(2)이 아님
    assert source_map.locate(["a a", "a a"], "a a a a") == [(0, 3), (4, 7)]


def test_mixed_rows_carry_the_positions_of_their_parts():
    from docling.chunking import HybridChunker
    tok = HybridChunker().tokenizer
    doc = _dash_doc()
    text, _ = source_map.source_text(doc)
    rows = strategies.langchain_sized(tok, 32)["mixed"]["run"](doc)["rows"]
    assert rows and all("at" in r for r in rows)
    assert all(r["at"] is None or text[r["at"][0]:r["at"][1]] == r["text"] for r in rows)


def test_layered_piece_without_a_single_span_gets_its_own_element_range():
    import strategies_layered as sl
    text = "앞\n\n“CRE”\n\nsignifica Comisión"
    p = {"text": "“CRE”\n\nsignifica Comisión", "at": None, "spans": [["#/a", 3, 8], ["#/b", 10, 28]]}
    assert sl.piece_at(text, p) == (3, 28)                                        # 찾지 않고 자기 요소 자리로
    assert sl.piece_at(text, p | {"spans": [["#/a", 3, 8]], "text": "다른 글"}) is None
