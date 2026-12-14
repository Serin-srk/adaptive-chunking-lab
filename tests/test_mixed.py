"""섞은 방식 — 표는 통째(크면 행 묶음 · 머리 반복), 글은 split, 자리 · 요소 연결."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import mixed  # noqa: E402

TABLE = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |"
TEXT = "Intro text here.\n\n" + TABLE + "\n\nOutro text."
S = TEXT.index("|")
E = S + len(TABLE)
words = lambda t: len(t.split())                       # 세기: 낱말 수(시험용)
by_para = lambda t: [p.strip() for p in t.split("\n\n") if p.strip()]


def test_small_table_stays_whole_and_text_is_split_around_it():
    parts = mixed.mixed_parts(TEXT, [(S, E)], by_para, words)
    assert [p["text"] for p in parts] == ["Intro text here.", TABLE, "Outro text."]
    assert parts[1]["at"] == (S, E) and TEXT[slice(*parts[0]["at"])] == "Intro text here."


def test_big_table_is_split_by_rows_with_header_repeated_and_row_positions():
    parts = mixed.table_parts(TEXT, S, E, words, size=16)   # 머리 + 2행 = 16낱말(한도 안) · 3행이면 21(넘침)
    assert [p["text"].splitlines()[2:] for p in parts] == [["| 1 | 2 |", "| 3 | 4 |"], ["| 5 | 6 |"]]
    assert all(p["text"].startswith("| a | b |\n|---|---|") and p["at"] is None for p in parts)
    head, rows = parts[1]["spans"]
    assert TEXT[head[0]:head[1]] == "| a | b |\n|---|---|" and TEXT[rows[0]:rows[1]] == "| 5 | 6 |"


def test_records_link_elements_by_position_and_count_tokens():
    els = [{"ref": "#/texts/0", "at": [0, 16]}, {"ref": "#/tables/0", "at": [S, E]}, {"ref": "#/texts/9", "at": None}]
    recs = mixed.records(mixed.table_parts(TEXT, S, E, words, size=16), els, words)
    assert recs[1]["refs"] == ["#/tables/0"] and recs[1]["spans"][1][1:] == [TEXT.index("| 5"), E]
    assert recs[0]["tokens"] == words(recs[0]["text"]) and recs[0]["input_tokens"] == recs[0]["tokens"] + 2
    run = {"source_text": TEXT, "elements": [{"ref": "#/tables/0", "label": "table", "at": [S, E]}]}
    assert mixed.build(run, by_para, words)["chunks"][1]["text"] == TABLE


def test_pieces_carry_their_kind_and_pictures_stay_whole_only_when_asked():
    pic = "Figure: a bar chart of output."
    text = "Intro text here.\n\n" + pic + "\n\n" + TABLE
    p0, t0 = text.index("Figure"), text.index("|")
    off = mixed.mixed_parts(text, [(t0, len(text))], lambda t: t.split(" of "), words)
    assert [p["kind"] for p in off][-1] == "table" and pic not in [p["text"] for p in off]          # 그림 끔: 글처럼 잘림
    on = mixed.mixed_parts(text, [(t0, len(text))], lambda t: t.split(" of "), words, [(p0, p0 + len(pic))])
    assert {"text": pic, "kind": "picture"}.items() <= next(p for p in on if p["kind"] == "picture").items()
    run = {"source_text": text, "elements": [{"ref": "#/pictures/0", "label": "picture", "at": [p0, p0 + len(pic)]},
                                             {"ref": "#/tables/0", "label": "table", "at": [t0, len(text)]}]}
    kinds = [c["kind"] for c in mixed.build(run, by_para, words, pictures=True)["chunks"]]
    assert kinds == ["text", "picture", "table"]


def test_fix_merges_tiny_text_pieces_and_compacts_table_embedding_text():
    text = "Intro text here that is long enough.\n\nok\n\n" + TABLE
    t0 = text.index("|")
    parts = mixed.mixed_parts(text, [(t0, len(text))], by_para, words)
    merged = mixed.merge_tiny(parts, text, words)
    assert [p["kind"] for p in parts] == ["text", "text", "table"] and len(merged) == 2      # 「ok」(1낱말)가 앞 글에 붙음
    assert merged[0]["text"].startswith("Intro") and merged[0]["text"].rstrip().endswith("ok") and merged[1]["kind"] == "table"
    padded = "| a     | b     |\n|-------|-------|\n| 1     | 2     |"
    assert mixed.compact(padded) == "| a | b |\n|---|---|\n| 1 | 2 |"
    recs = mixed.records([{"text": padded, "at": (0, len(padded)), "spans": [(0, len(padded))], "kind": "table"}], [], words, compact_tables=True)
    assert recs[0]["text"] == padded and recs[0]["context"] == mixed.compact(padded)      # 넘기는 글은 그대로, 임베딩 글만 줄임
    run = {"source_text": text, "elements": [{"ref": "#/tables/0", "label": "table", "at": [t0, len(text)]}]}
    assert len(mixed.build(run, by_para, words)["chunks"]) == 3 and len(mixed.build(run, by_para, words, fix=True)["chunks"]) == 2
