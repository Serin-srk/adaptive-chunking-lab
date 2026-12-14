import re
import sys
from pathlib import Path

from docling_core.types.doc import DocItemLabel, DoclingDocument

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import strategies_sentence as ss  # noqa: E402


class WordTokenizer:
    """한 단어 = 한 토큰인 가짜 토크나이저 — 모델을 내려받지 않는다. 진짜 토크나이저와 같은 부분(글자 위치표·count_tokens)만 흉내."""

    def tokenizer(self, text, **_):
        return {"offset_mapping": [m.span() for m in re.finditer(r"\S+", text)]}

    def count_tokens(self, text):
        return len(text.split())


def _doc():
    doc = DoclingDocument(name="t")
    doc.add_heading(text="Alpha")
    doc.add_text(label=DocItemLabel.TEXT, text="One a. Two b. Three c.")
    doc.add_text(label=DocItemLabel.TEXT, text="Four d. Five e.")
    doc.add_heading(text="Beta")
    doc.add_text(label=DocItemLabel.TEXT, text="Six f. Seven g. Eight h.")
    return doc


def test_sentence_spans_split_on_punctuation_and_newlines():
    text = "첫째 문장입니다. 둘째는요?  셋째!\n줄바꿈 문장\n\n끝"
    assert [text[s:e] for s, e in ss.sentence_spans(text)] == ["첫째 문장입니다.", "둘째는요?", "셋째!", "줄바꿈 문장", "끝"]
    assert ss.sentence_spans("x. y", base=10) == [(10, 12), (13, 14)]   # base 만큼 밀린 위치
    assert ss.sentence_spans("  \n ") == []


def test_pack_never_cuts_a_sentence_and_keeps_long_one_alone():
    text = "aa bb cc. dd ee ff gg hh ii jj. kk ll. mm nn."  # 3·7·2·2 단어
    pieces = ss.pack_split(WordTokenizer(), 5)(text)
    assert pieces == ["aa bb cc.", "dd ee ff gg hh ii jj.", "kk ll. mm nn."]  # 7단어 문장은 한도 5를 넘어도 혼자
    sentences = [text[s:e] for s, e in ss.sentence_spans(text)]
    assert all(any(piece.count(s) for piece in pieces) for s in sentences)  # 모든 문장이 어느 조각 안에 통째로 있다
    assert all(piece.strip().endswith(".") for piece in pieces)             # 어떤 조각도 문장 중간에서 끝나지 않는다


def test_sliding_windows_overlap_by_half_and_cover_text():
    text = " ".join(f"w{i}" for i in range(10))
    pieces = ss.sliding_split(WordTokenizer(), 4)(text)
    assert [p.split() for p in pieces] == [["w0", "w1", "w2", "w3"], ["w2", "w3", "w4", "w5"], ["w4", "w5", "w6", "w7"],
                                           ["w6", "w7", "w8", "w9"]]                    # 창 4, 미는 칸 2
    assert ss.sliding_split(WordTokenizer(), 4)("w0 w1") == ["w0 w1"]                   # 짧은 글은 창 하나


def test_sized_rows_map_back_to_items():
    doc = _doc()
    rows = ss.text_run(ss.pack_split(WordTokenizer(), 6))(doc)["rows"]
    assert rows and all(r["items"] for r in rows)
    assert "Alpha" in rows[0]["headings"]


def test_sentence_window_parent_has_two_each_side_and_stops_at_heading():
    result = ss.window_run(_doc())
    rows, parents = result["rows"], result["parents"]
    by_text = {r["text"]: r for r in rows}
    assert len(parents) == len(rows) and [r["parent"] for r in rows] == list(range(len(rows)))   # 행마다 부모 하나

    def parent(sentence):
        return parents[by_text[sentence]["parent"]]["text"]

    # 절 Alpha = 「# Alpha」 · One · Two · Three · Four · Five (제목 줄도 문장 하나)
    assert parent("Three c.").split("\n\n")[0].startswith("One a.") and parent("Three c.").endswith("Five e.")  # ±2
    assert "# Alpha" not in parent("Three c.")
    assert parent("One a.").startswith("# Alpha") and parent("One a.").endswith("Three c.")   # 절 맨 앞이라 앞쪽이 모자람
    assert parent("Five e.").endswith("Five e.") and "Six f." not in parent("Five e.")        # 절 끝 — Beta 로 넘어가지 않음
    assert parent("Six f.").startswith("# Beta") and "Five e." not in parent("Six f.")        # Beta 첫 문장 — Alpha 로 가지 않음
    assert parents[by_text["Six f."]["parent"]]["items"]                                      # 부모에도 원본 요소가 붙는다


def test_hier_semantic_never_mixes_sections():
    seen = []

    def fake_semantic(section):  # 문장마다 조각 하나(가장 잘게) — 절 경계를 넘나드는지만 본다
        seen.append(section)
        return [text for text in re.split(r"(?<=[.?!])\s+", section) if text]

    doc = _doc()
    rows = ss.hier_run(fake_semantic)(doc)["rows"]
    heads = [r["headings"] for r in rows]
    for r in rows:
        assert not ("Four d." in r["text"] and "Six f." in r["text"])
        assert not ("Alpha" in r["text"] and "Beta" in r["text"])
    assert len(seen) == 2 and not any("Beta" in s for s in seen[:1]) and not any("Alpha" in s for s in seen[1:])  # 절마다 따로 호출
    assert rows[0]["text"].startswith("# Alpha One a.")                        # 제목은 첫 조각에 붙는다
    assert heads[0] == ["Alpha"] and heads[-1] == ["Beta"]
    assert [r["text"] for r in rows if "# Beta" in r["text"]] == ["# Beta Six f."]


def test_hier_semantic_keeps_short_section_whole():
    doc = DoclingDocument(name="t")
    doc.add_heading(text="Only")
    doc.add_text(label=DocItemLabel.TEXT, text="Lonely.")
    doc.add_heading(text="Empty")
    calls = []
    rows = ss.hier_run(lambda s: calls.append(s) or [s])(doc)["rows"]
    assert [r["text"] for r in rows] == ["# Only Lonely.", "# Empty"]
    assert calls == ["Lonely."]                                     # 제목뿐인 절(문장 1개)은 쪼개기 호출 없이 통째로


def test_hier_semantic_heading_only_section_with_many_sentences():
    # 재현(2026-11-24 doc 15): 내용 없이 제목만 있는 절인데 제목에 문장이 여럿 → IndexError 로 내보내기가 멈췄다
    doc = DoclingDocument(name="t")
    doc.add_heading(text="Note. Figures are in US$. Values are approximate.")
    doc.add_heading(text="Next")
    doc.add_text(label=DocItemLabel.TEXT, text="Body.")
    rows = ss.hier_run(lambda s: [s])(doc)["rows"]
    assert rows[0]["text"] == "# Note. Figures are in US$. Values are approximate."
    assert any("Body." in r["text"] for r in rows)
