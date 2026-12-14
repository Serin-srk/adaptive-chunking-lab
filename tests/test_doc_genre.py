"""문서 종류 알아보기(논문 · 재무 · 기타) — 규칙의 갈림길마다 하나"""
import doc_genre as g

FILL = "\n".join(f"Body sentence number {i} about the topic." for i in range(80))


def test_paper_needs_references_and_abstract_or_structure():
    text = f"# Abstract\nWe study X.\n# Introduction\n{FILL}\nSmith et al. showed [1], [2].\n# Results\nok\n# Conclusion\nok\n# References\n[1] A. B."
    assert g.classify(text)["genre"] == "논문"


def test_wiki_with_references_but_no_abstract_is_other():
    text = f"# History\n{FILL}\nIt was won [1][2][3].\n# Legacy\nx\n# References\n1. site"
    assert g.classify(text)["genre"] == "기타"


def test_financial_report_needs_five_statement_concepts():
    text = FILL + "\nConsolidated Balance Sheets\nConsolidated Statements of Operations\nStatements of Cash Flows\nRetained earnings\nEarnings per share\n"
    assert g.classify(text)["genre"] == "재무"


def test_contract_naming_a_few_statements_is_other():
    text = FILL + "\nThe Borrower shall deliver its balance sheet, statement of operations and statement of cash flows, audited by an independent auditor."
    assert g.classify(text)["genre"] == "기타"  # 개념 넷 — 다섯 미만


def test_same_concept_in_two_languages_counts_once():
    text = FILL + "\nBalance sheet 재무상태표 貸借対照表\n손익계산서\n현금흐름표\n이익잉여금"
    assert g.classify(text)["genre"] == "기타"  # 개념 넷


def test_short_text_is_other_and_unsure():
    r = g.classify("# Abstract\nshort\n# References\n[1]")
    assert r["genre"] == "기타" and r["sure"] is False
