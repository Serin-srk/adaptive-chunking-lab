"""콘텐츠 블록(A1) — 8종 · 자리 · 관계 · 조항(문서 종류와 상관없이) · 목차 · 결정성"""
import content_blocks as cb


def run(*items):
    """(라벨, 글[, 단계]) 목록 → run.json 모양 — 글이 빈 요소는 자리 없음(그림 설명 없는 그림처럼)"""
    parts, els, pos = [], [], 0
    for n, it in enumerate(items):
        label, text = it[0], it[1]
        e = {"ref": f"#/x/{n}", "label": label, "text": text, "at": None}
        if len(it) > 2:
            e["level"] = it[2]
        if text:
            e["at"] = [pos, pos + len(text)]
            parts.append(text)
            pos += len(text) + 2
        els.append(e)
    return {"source_text": "\n\n".join(parts), "elements": els}


TABLE = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |"


def kinds(built):
    return [b["kind"] for b in built["blocks"]]


def test_eight_kinds_positions_and_relations():
    r = run(("page_header", "머리말"), ("title", "보고서"), ("text", "첫 문단."), ("caption", "표 1. 값"), ("table", TABLE),
            ("footnote", "주: 단위 원"), ("picture", "막대 그림 설명"), ("caption", "그림 1"), ("text", "앞 설명:"), ("formula", "y = ax + b"),
            ("table", TABLE), ("list_item", "가. 하나"), ("list_item", "나. 둘"), ("section_header", "2. 방법", 1), ("text", "둘째 문단."))
    b = cb.build(r)
    assert kinds(b) == ["heading", "text", "table", "figure", "text", "formula", "table", "list", "heading", "text"]
    blocks = b["blocks"]
    assert [p["label"] for p in blocks[2]["parts"]] == ["caption", "table", "footnote"]  # 표 + 앞 캡션 + 표 각주
    assert [p["label"] for p in blocks[3]["parts"]] == ["picture", "caption"]            # 그림 + 뒤 캡션
    assert blocks[5]["defines"] == 6 and blocks[6]["continues"] is None                    # 수식 → 다음 표 · 떨어진 표는 이어짐 아님
    assert blocks[2]["features"]["rows"] == 3 and blocks[2]["features"]["cols"] == 2 and blocks[7]["features"]["items"] == 2
    assert blocks[9]["path"] == ["2. 방법"] and blocks[9]["prev"] == 8 and blocks[1]["next"] == 2
    c = cb.check(r, b)
    assert c == {"missing": [], "double": [], "text_ok": True}


def test_article_clause_found_in_any_document_with_sub_items_inside():
    r = run(("text", "이 문서는 약관 시정 요청이다."), ("text", "제1조(목적) 이 약관은 서비스 이용 조건을 정한다."), ("list_item", "① 회사는 알린다."),
            ("list_item", "1. 첫째 호"), ("text", "제2조(정의) 용어의 뜻은 다음과 같다."), ("table", TABLE), ("section_header", "부록"))
    b = cb.build(r, clause_doc=False)
    assert kinds(b) == ["text", "clause", "mixed", "heading"]
    first, second = b["blocks"][1], b["blocks"][2]
    assert len(first["parts"]) == 3 and [p["level"] for p in first["parts"]] == [1, 2, 1] and first["features"]["subparts"] == 2
    assert second["contains"] == ["clause", "table"] and second["by"] == "조 번호"


def test_sentence_numbers_and_report_sections_are_not_clauses():
    r = run(("text", "Section 2 describes the method."), ("section_header", "Section 1: Leadership"), ("text", "Article 3 shows that x."))
    assert "clause" not in kinds(cb.build(r))
    assert kinds(cb.build(run(("section_header", "Section 1: Leadership"), ("text", "The provider shall..."), ("section_header", "Section 2: Fees"),
                              ("text", "Fees are due.")), clause_doc=True)) == ["clause", "clause"]  # 조항식 문서에서는 Section 도 조


def test_numbered_paragraphs_are_clauses_only_in_clause_documents():
    items = (("text", "1. The Supplier shall deliver."), ("text", "(a) on time;"), ("text", "2. The Buyer shall pay."))
    assert kinds(cb.build(run(*items), clause_doc=True)) == ["clause", "clause"]
    assert "clause" not in kinds(cb.build(run(*items), clause_doc=False))


def test_deeper_numbered_heading_stays_inside_the_clause():
    r = run(("section_header", "1 Definitions and interpretation"), ("section_header", "1.1 Definitions"), ("text", '"Affiliate" means a subsidiary.'),
            ("section_header", "2 Conditions precedent"), ("text", "The guarantee is subject to conditions."))
    b = cb.build(r, clause_doc=True)
    assert kinds(b) == ["clause", "clause"] and len(b["blocks"][0]["parts"]) == 3


def test_table_of_contents_lines_are_not_clauses():
    r = run(("list_item", "Artículo 1"), ("list_item", "Artículo 2"), ("list_item", "Artículo 3"), ("section_header", "Artículo 1. Objeto."), ("text", "Esta ley regula."))
    b = cb.build(r)
    assert kinds(b) == ["list", "clause"] and b["blocks"][1]["number"].startswith("Artículo 1.")


def test_table_split_over_pages_is_linked():
    b = cb.build(run(("table", TABLE), ("table", "| a | b |\n|---|---|\n| 5 | 6 |"), ("table", "| c | d |\n|---|---|\n| 7 | 8 |")))
    assert [x["continues"] for x in b["blocks"]] == [None, 0, None]


def test_neighbouring_table_and_picture_without_shared_caption_stay_apart():
    assert kinds(cb.build(run(("table", TABLE), ("picture", "아이콘")))) == ["table", "figure"]


def test_picture_without_text_uses_caption_or_is_skipped():
    b = cb.build(run(("picture", ""), ("caption", "그림 2. 구조"), ("picture", ""), ("text", "본문")))
    assert kinds(b) == ["figure", "text"] and b["blocks"][0]["parts"][0]["at"] is None
    assert b["skipped"] == ["#/x/2"]


def test_same_input_same_output():
    r = run(("title", "T"), ("text", "제1조(목적) 목적."), ("list_item", "가. 하나"), ("formula", "E = mc^2"), ("table", TABLE))
    assert cb.build(r, clause_doc=True) == cb.build(r, clause_doc=True)


def test_empty_element_is_not_a_clause_head():
    """빈 글 요소는 조항식 문서에서도 조 머리가 아님 — 「"" in QUOTES」 가 참이라 정의 조항(2단계)으로 읽혀 적응형이 멈췄음(R16 · A3_AU 실측)"""
    r = run(("section_header", "1. 목적", 1), ("text", "첫 문단."), ("text", ""), ("section_header", "2. 범위", 1), ("text", "둘째 문단."))
    assert cb.level("") is None
    assert all(b["at"] for b in cb.build(r, clause_doc=True)["blocks"])  # 글 없는 블록 없음


def test_text_outside_the_body_is_not_a_clause_head():
    """본문 밖 글(워드 머리말의 날짜 「30 May 2019」)은 글은 있어도 자리가 없음 — 번호 30 으로 읽혀 자리 없는 조항이 되고 적응형이 멈췄음(NDA 워드 · 2026-12-30)"""
    r = run(("text", "1. First term."), ("text", ""), ("text", "More on the first term."), ("text", "2. Second term."), ("text", ""))
    for i in (1, 4):
        r["elements"][i]["text"] = "30 May 2019"
    b = cb.build(r, clause_doc=True)["blocks"]
    assert [x["number"] for x in b] == ["1. First term.", "2. Second term."] and "More on" in b[0]["text"]
