"""큰 엑셀 시트 순위(card_rank.identity · 2026-12-04) — 해 ↔ 분기 시트 · 명목 ↔ 실질 표 · 섞인 시트 · 제목 없는 카드"""
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import card_rank  # noqa: E402

ROWS = ["Personal consumption expenditures", "  Goods", "  Services", "  Exports", "    Goods", "    Services"]


def book(path: Path, sheets: dict) -> Path:
    """큰 통계표 꼴 — 제목 · 단위 줄 · 빈 줄 · 「Line」 머리 · 줄 번호 · 행 이름 · 값"""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, (title, unit, cols) in sheets.items():
        ws = wb.create_sheet(name)
        ws.append([title]), ws.append([unit]), ws.append([]), ws.append(["Line", None, *cols])
        for n, r in enumerate(ROWS, 1):
            ws.append([str(n), r, *[1000.5 + 37 * n + 3 * j for j in range(len(cols))]])
    wb.save(path)
    return path


def card(path: Path, sheet: str, score: float) -> tuple:
    return ({"name": sheet, "meta": {"expand": {"table_lookup": True}, "source": str(path)}, "rows": [{"loc": {"sheets": [sheet], "table": 0}}]}, 0, score)


def order_of(items, query):
    return [d["name"] for d, _, _ in card_rank.rerank(items, query, lambda t: t[2])]


YEARS, QUARTERS = ["2018", "2019", "2020"], ["2019Q3", "2019Q4", "2020Q1", "2020Q2"]


def test_glued_quarter_headers_are_quarters():
    assert card_rank.grain("2020Q2", label=True) == "q" and card_rank.grain("1947Q1", label=True) == "q"
    assert card_rank.grain("2019", label=True) == "y" and card_rank.grain("Total 2019", label=True) is None


def test_year_question_lifts_the_annual_sheet_over_the_quarterly_one(tmp_path):
    p = book(tmp_path / "accounts.xlsx", {"T1-Q": ("Table 1. Exports", "[Millions of dollars] Seasonally adjusted at annual rates", QUARTERS),
                                      "T1-A": ("Table 1. Exports", "[Millions of dollars]", YEARS)})
    items = [card(p, "T1-Q", 0.60), card(p, "T1-A", 0.50)]
    assert order_of(items, "What were exports of services in 2020, in millions of dollars?")[0] == "T1-A"          # 전엔 분기 시트
    assert order_of(items, "What were exports of services in the second quarter of 2020?")[0] == "T1-Q"


def test_sheet_with_year_columns_and_quarter_rows_is_not_pushed_down_for_a_year_question(tmp_path):
    wb = openpyxl.Workbook()
    main = wb.active
    main.title = "Main Table"
    main.append(["Column1", "2024", "2025"])
    for r in ["Coal", "Solar", "2024 1st quarter", "2024 2nd quarter", "2025 1st quarter", "2025 2nd quarter", "2025 3rd quarter"]:
        main.append([r, 14.5, 20.25])
    annual = wb.create_sheet("Annual")
    annual.append(["Column1", "2023", "2024", "2025"])
    for r in ["Coal", "Solar"]:
        annual.append([r, 11.5, 14.5, 20.25])
    wb.save(tmp_path / "trend_b.xlsx")
    items = [card(tmp_path / "trend_b.xlsx", "Main Table", 0.60), card(tmp_path / "trend_b.xlsx", "Annual", 0.47)]
    assert order_of(items, "How much solar did all companies generate in 2025?")[0] == "Main Table"      # 가장 많은 세밀도(분기)로 보면 밀림


def test_title_word_missing_from_the_question_pushes_that_table_down(tmp_path):
    p = book(tmp_path / "accounts.xlsx", {"T10106-A": ("Table 1.1.6. Real Gross Domestic Product, Chained Dollars", "[Millions of chained (2017) dollars]", YEARS),
                                      "T10105-A": ("Table 1.1.5. Gross Domestic Product", "[Millions of dollars]", YEARS),
                                      "T10101-A": ("Table 1.1.1. Percent Change From Preceding Period in Real Gross Domestic Product", "[Percent]", YEARS)})
    items = [card(p, "T10106-A", 0.52), card(p, "T10105-A", 0.50), card(p, "T10101-A", 0.49)]  # 코사인 차 0.01 ~ 0.02
    assert order_of(items, "What were US exports of services in 2019, in millions of current dollars?")[0] == "T10105-A"   # 전엔 실질 표
    assert order_of(items, "What were real US exports of services in 2019, in millions of chained 2017 dollars?")[0] == "T10106-A"
    assert order_of(items, "By what percent did real US exports of services change from the preceding year in 2019?")[0] == "T10101-A"
    assert order_of(items, "What was the percentage change in real US exports of services from the preceding year in 2019?")[0] == "T10101-A"  # 질문 「percentage」 ↔ 제목 「Percent」
    keys = [(str(p), s, 0) for s in ("T10106-A", "T10105-A", "T10101-A")]
    same = lambda q: card_rank.identity(keys, q, card_rank.query_tokens(q))[2]  # noqa: E731
    assert same("percentage change from preceding period") == same("percent change from preceding period")      # 제목 낱말이 질문 낱말의 앞부분이어도 있음


def test_card_without_a_title_counts_as_missing_every_title_word(tmp_path):
    p = book(tmp_path / "accounts.xlsx", {"T1-A": ("Table 1. Exports", "[Millions of dollars]", YEARS)})
    wb = openpyxl.load_workbook(p)
    wb.create_sheet("Cover").append(["Energy Trends"])                                                           # 표 없는 표지
    wb.save(p)
    got = card_rank.identity([(str(p), "Cover", 0), (str(p), "T1-A", 0)], "exports of services", card_rank.query_tokens("exports of services"))
    assert got == [-card_rank.TITLE, 0]                                                                           # 표지 카드가 감점 없이 올라옴


def test_points_only_reorder_sheets_within_one_file(tmp_path):
    a = book(tmp_path / "a.xlsx", {"T1-A": ("Table 1. Exports", "[Millions of dollars]", YEARS)})
    b = book(tmp_path / "b.xlsx", {"T2-Q": ("Table 2. Real Exports, Chained Dollars", "[Millions]", QUARTERS)})
    q = "What were exports of services in 2020?"
    assert card_rank.identity([(str(a), "T1-A", 0), (str(b), "T2-Q", 0)], q, card_rank.query_tokens(q)) == [0, 0]   # 다른 파일 카드(제목 쓰는 법이 다름)끼리는 안 바꿈


def test_title_words_come_from_the_table_name_without_notes_or_guide_lines(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Main table"
    ws.append(["Table 5.4 Electricity production and availability, main table (TWh) [note 1][note 6]"])
    ws.append(["This worksheet contains one table"])
    ws.append(["Column1", "2024", "2025"])
    ws.append(["Wind", 81.5, 83.25]), ws.append(["Solar", 15.5, 20.25])
    wb.save(tmp_path / "trend_c.xlsx")
    got = card_rank.title_words(str(tmp_path / "trend_c.xlsx"), "Main table", 0)
    assert {"electricity", "main"} <= got and not got & {"note", "worksheet", "contains"}                         # 안내 줄 · 각주가 빠짐 몫을 키웠음


def test_sheet_name_word_missing_from_the_question_pushes_a_regional_sheet_down(tmp_path):
    p = book(tmp_path / "trend_d.xlsx", {"Quarter": ("Renewable quarterly electricity generation, quarterly data", "[GWh]", QUARTERS),
                                      "England - Qtr": ("Renewable quarterly electricity generation in England", "[GWh]", QUARTERS),
                                      "Scotland - Qtr": ("Renewable quarterly electricity generation in Scotland", "[GWh]", QUARTERS),
                                      "Wales - Qtr": ("Renewable quarterly electricity generation in Wales", "[GWh]", QUARTERS)})
    items = [card(p, "England - Qtr", 0.55), card(p, "Quarter", 0.54), card(p, "Scotland - Qtr", 0.53), card(p, "Wales - Qtr", 0.52)]
    assert order_of(items, "What was UK hydro electricity generation in the 4th quarter of 2019 (GWh)?")[0] == "Quarter"   # 제목만 보면 「england」 · 「data」 가 하나씩 빠져 같았음
    assert order_of(items, "What was hydro electricity generation in England in the 4th quarter of 2019?")[0] == "England - Qtr"
    q = "What was UK hydro electricity generation in the 4th quarter of 2019 (GWh)?"
    got = card_rank.identity([(str(p), s, 0) for s in ("Quarter", "England - Qtr", "Scotland - Qtr", "Wales - Qtr")], q, card_rank.query_tokens(q))
    assert got[0] > got[1]                                                                                         # 시트 이름 「Quarter」 는 질문에 있고 「England」 는 없음


def test_cards_past_the_first_thirty_can_be_lifted(tmp_path):
    p = book(tmp_path / "accounts.xlsx", {"T1-A": ("Table 1. Real Exports, Chained Dollars", "[Millions of chained (2017) dollars]", YEARS),
                                      "T2-A": ("Table 2. Exports", "[Millions of dollars]", YEARS)})
    filler = [card(tmp_path / f"gone{n}.xlsx", f"F{n}", 0.60 - n / 1000) for n in range(40)]                      # 원본 없는 카드 — 낱말 · 제목 점수 0
    items = [card(p, "T1-A", 0.61), *filler, card(p, "T2-A", 0.55)]                                               # 정답이 표 카드 42장 중 42째(코사인 47위)
    assert order_of(items, "What were exports of services in 2019, in millions of dollars?").index("T2-A") < 2


def test_word_weights_come_from_the_first_thirty_cards_only(tmp_path):
    p = book(tmp_path / "accounts.xlsx", {"T1-A": ("Table 1. Exports", "[Millions of dollars]", YEARS),
                                      "T9-A": ("Table 9. Exports was revised", "[Millions of dollars]", YEARS)})
    filler = [card(tmp_path / f"gone{n}.xlsx", f"F{n}", 0.60 - n / 1000) for n in range(38)]
    items = [card(p, "T1-A", 0.56), *filler, card(p, "T9-A", 0.55)]                                               # 「was」 는 앞 30장 밖 카드에만
    assert order_of(items, "What was exports of services in 2019, in millions of dollars?")[0] == "T1-A"          # 먼 카드에만 있는 흔한 낱말이 무게를 키워 1위가 바뀌었음
