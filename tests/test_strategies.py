import sys
from pathlib import Path

from docling_core.types.doc import DocItemLabel, DoclingDocument

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import source_map as strategies  # noqa: E402
import strategies as methods  # noqa: E402


def test_locate_survives_whitespace_changes():
    text = "제1조 목적\n\n이 절차는  가상도서관의\n자료대출 사무에 필요한 사항을 정한다."
    pieces = ["제1조 목적 이 절차는 가상도서관의", "자료대출 사무에 필요한 사항을 정한다."]  # Semantic 처럼 공백이 바뀐 조각
    at = strategies.locate(pieces, text)
    assert text[at[0][0]:at[0][1]].startswith("제1조") and text[at[0][0]:at[0][1]].endswith("가상도서관의")
    assert text[at[1][0]:at[1][1]] == pieces[1]


def test_locate_handles_overlap_and_missing():
    text = "가나다라마바사아자차"
    at = strategies.locate(["가나다라마", "마바사아", "없는글", "자차"], text)
    assert at == [(0, 5), (4, 8), None, (8, 10)]   # 겹친 조각도 차례대로, 못 찾으면 None


def test_text_run_maps_pieces_back_to_items():
    doc = DoclingDocument(name="t")
    head = doc.add_heading(text="제1장 총칙")
    first = doc.add_text(label=DocItemLabel.TEXT, text="첫 문단입니다.")
    second = doc.add_text(label=DocItemLabel.TEXT, text="둘째 문단입니다.")
    text, spans = strategies.source_text(doc)
    assert text == "# 제1장 총칙\n\n첫 문단입니다.\n\n둘째 문단입니다."
    rows = strategies.text_run(lambda t: ["첫 문단입니다. 둘째", "문단입니다."])(doc)["rows"]
    assert [it.self_ref for it in rows[0]["items"]] == [first.self_ref, second.self_ref]
    assert rows[0]["headings"] == ["제1장 총칙"]
    assert head.self_ref not in [it.self_ref for it in rows[0]["items"]]
    # 둘째 조각 「문단입니다.」 는 앞 문단이 아니라 둘째 문단에 있어야 한다
    assert [it.self_ref for it in rows[1]["items"]] == [second.self_ref]


def _law_doc():
    doc = DoclingDocument(name="t")
    doc.add_heading(text="제1장 총칙")
    doc.add_text(label=DocItemLabel.TEXT, text="제1조(목적) 이 규정은 목적을 정한다.")
    doc.add_text(label=DocItemLabel.TEXT, text="①항 설명입니다.")
    doc.add_text(label=DocItemLabel.TEXT, text="제2조(정의) 용어를 정한다.")
    doc.add_heading(text="제2장 보칙")
    doc.add_text(label=DocItemLabel.TEXT, text="제3조(시행) 공포한 날부터 시행한다.")
    return doc


def test_clause_groups_start_at_clauses_and_headings():
    doc = _law_doc()
    assert methods.has_clauses(doc) is None
    rows = strategies.group_rows(doc, lambda it: strategies.is_heading(it) or methods.clause_start(it))
    starts = [r["text"].splitlines()[0] for r in rows]
    assert starts == ["# 제1장 총칙", "제1조(목적) 이 규정은 목적을 정한다.", "제2조(정의) 용어를 정한다.",
                      "# 제2장 보칙", "제3조(시행) 공포한 날부터 시행한다."]
    assert rows[1]["context"].startswith("제1장 총칙\n") and "①항" in rows[1]["text"]  # 조항 + 딸린 항, 제목 붙임


def test_applies_rules_skip_with_reason():
    doc = DoclingDocument(name="t")
    doc.add_text(label=DocItemLabel.TEXT, text="조항이 없는 글")
    assert "조항 표시" in methods.has_clauses(doc)
    assert "쪽 정보" in methods.has_pages(doc)       # 쪽이 없는 형식


def test_fixed_split_keeps_original_text():
    from docling.chunking import HybridChunker
    tok = HybridChunker().tokenizer
    text = "가상도서관 자료대출 사무처리규정 제1조 목적 " * 20
    pieces = methods.fixed_split(tok, 32)(text)
    assert len(pieces) > 1 and all(p in text for p in pieces)       # 원문 그대로 잘라 냄(소문자화 등 없음)
    # 단어 중간에서 자르면 다시 셀 때 토큰이 조금 늘어난다(낱말 조각 경계가 바뀜) — 기준선 방식의 실제 성질
    assert all(tok.count_tokens(p) <= 32 + 8 for p in pieces)


def test_parent_child_maps_children_to_sections():
    from docling.chunking import HybridChunker
    doc = _law_doc()
    out = methods.parent_child_run(HybridChunker())(doc)
    assert len(out["parents"]) == 2 and out["parents"][1]["text"].startswith("# 제2장 보칙")
    last = out["rows"][-1]
    assert "제3조" in last["text"] and last["parent"] == 1


def _bge():
    from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
    return HuggingFaceTokenizer.from_pretrained(methods.SEMANTIC_MODEL)


def test_sized_methods_share_one_tokenizer_with_their_size():
    tok = _bge()
    for n in (128, 1024):
        docling = methods.docling_sized(tok, n)
        assert docling["hybrid"]["method"]["params"]["토큰 한도"] == n
        assert docling["hybrid"]["method"]["params"]["토크나이저"] == "BAAI/bge-m3"
        lang = methods.langchain_sized(tok, n)
        assert lang["recursive"]["method"]["params"]["겹침(토큰)"] == n // 8
        assert lang["fixed"]["method"]["params"]["토크나이저"] == "BAAI/bge-m3"
    assert methods.sized(tok, 128).tokenizer is tok.tokenizer   # 한도만 다르고 같은 토크나이저 객체


def test_bge_counts_korean_without_jamo_split():
    tok = _bge()
    assert tok.count_tokens("제1조(목적)") <= 8                # MiniLM 은 자모로 쪼개 10개 넘음
    assert tok.tokenizer.num_special_tokens_to_add() == 2      # <s> </s> — 입력 토큰 = 셈 + 2
