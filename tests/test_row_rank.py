"""조회 행 · 열 고르기(table-search-3 · 2026-12-03) — 낱말 희귀도 · 각주 표시 · 붙은 열 이름 · 한 글자씩 띄운 한글 · 행 이름 열 없는 표"""
import csv
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import table_search as ts  # noqa: E402


def xlsx(path: Path, rows: list) -> Path:
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(path)
    return path


def first_row(got: dict) -> str:
    return got["cells"][0]["row"]


def test_word_in_one_row_beats_words_spread_over_many_rows(tmp_path):
    names = ["Indigenous production", "Crude oil", "NGLs", "Feedstocks", "Imports", "Crude oil & NGLs", "Feedstocks", "Exports",
             "Crude oil & NGLs", "Total supply", "Total demand"]
    rows = [["Column1", "2009", "2010"]] + [[n, 1000.5 * (i % 4 + 1), 2000.25 * (i % 3 + 1) + i] for i, n in enumerate(names)]
    p = xlsx(tmp_path / "trend_a.xlsx", rows)
    got = ts.lookup(p, "Sheet", "What were total UK imports of crude oil, NGLs and feedstocks in 2010 (thousand tonnes)?")
    assert first_row(got) == "Imports" and got["cells"][0]["cell"] == "Sheet!C6"     # 전엔 「Crude oil & NGLs」(낱말 셋)
    got = ts.lookup(p, "Sheet", "What was total UK demand for crude oil, NGLs and feedstocks in 2009?")
    assert first_row(got) == "Total demand"


def test_footnote_marks_do_not_match_numbers_in_the_question(tmp_path):
    names = ["All companies Coal", "All companies Renewables [note 2]", "All companies Low carbon [note 2]", "All companies Gas", "All companies Oil", "Other Gas"]  # 각주 줄이 앞 — 각주를 세면 동점에서 앞이 이김
    rows = [["Column1", "Quarter 1", "Quarter 2"]] + [[n, 10.5 * (i % 3 + 1), 7.25 * (i % 2 + 1)] for i, n in enumerate(names)]
    got = ts.lookup(xlsx(tmp_path / "trend_b.xlsx", rows), "Sheet", "How much gas did all companies use in Quarter 2?")
    assert first_row(got) == "All companies Gas"                                # 「Quarter 2」 의 2 가 [note 2] 에 맞았음


def test_glued_column_names_are_split_but_units_are_not():
    assert {"spot", "price", "dkk"} <= ts.words("SpotPriceDKK") and {"hour", "utc"} <= ts.words("HourUTC")
    assert ts.words("GWh") == {"gwh"} and ts.words("kWh") == {"kwh"} and ts.words("Annual (GWh)") == {"annual", "gwh"}


def test_glued_price_column_is_passed_before_the_date_columns(tmp_path):
    rows = [["HourUTC", "HourDK", "PriceArea", "SpotPriceDKK", "SpotPriceEUR"]]
    for h in range(24):
        rows.append([f"2023-11-02T{h:02d}:00:00", f"2023-11-02T{(h + 1) % 24:02d}:00:00", "DK1", f"{400 + h}.5", f"{50 + h}.5"])
    with open(tmp_path / "dksp.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    got = ts.lookup(tmp_path / "dksp.csv", "(CSV)", "What was the DK1 spot price in DKK for the hour starting 09:00 UTC on 2 November 2023?")
    assert "409.5" in [c["value"] for c in got["cells"]]                       # 전엔 HourUTC · HourDK 만
    assert got["cells"][0]["column"] == "SpotPriceDKK"                         # 날짜가 맞은 열(조건)은 뒤로


def test_hangul_spaced_one_letter_at_a_time_matches():
    assert ts.words("교   육") == {"교육"} and ts.words("보 건") == {"보건"}
    assert ts.words("주거 · 수도 · 광열") == {"주거", "수도", "광열"}


def test_table_whose_name_column_comes_after_numbers_uses_the_text_cells(tmp_path):
    rows = [["SISTEMA", "ZONA", "REGION", "NOMBREREG", "LIMENE"], [1, 1, 1, "CENTRAL", 3200000], [1, 2, 1, "ORIENTAL- POZA RICA", 235000],
            [1, 2, 8, "ORIENTAL- IXTEPEC", 1225000], [1, 3, 6, "OCCIDENTAL-TEPIC", 120000]]
    got = ts.lookup(xlsx(tmp_path / "region.xlsx", rows), "Sheet", "¿Qué LIMENE tiene la región ORIENTAL- IXTEPEC?")
    assert "ORIENTAL- IXTEPEC" in first_row(got) and "1225000" in [c["value"] for c in got["cells"]]   # 전엔 행 이름이 비어 첫 행


def test_years_keep_full_weight_but_other_numbers_are_discounted(tmp_path):
    names = ["2023", "2024", "2025", "Total", "2024 1st quarter", "2024 2nd quarter", "2025 1st quarter", "2025 2nd quarter"]  # 해 줄 · 합계 · 분기 줄(ET 5.4 Main table 꼴)
    rows = [["Column1", "Coal", "Total wind"]] + [[n, 3.5 * (i % 3 + 1), 70.25 + i * 1.5] for i, n in enumerate(names)]
    got = ts.lookup(xlsx(tmp_path / "trend_c.xlsx", rows), "Sheet", "How much did total wind change from 2024 to 2025 (TWh)?")
    assert {c["row"] for c in got["cells"][:2]} == {"2024", "2025"}          # 해를 깎으면 「Total」 이 이김
    names = ["Mesa La Paz", "San Luis de la Paz 1", "Necaxa 1", "Ticul 1", "Delicias 1", "La Paz Sur"]
    rows = [["NOMBRE", "CENTRAL", "FACTORP"]] + [[n, 1 + i % 2, 0.25 + i * 0.03] for i, n in enumerate(names)]
    got = ts.lookup(xlsx(tmp_path / "people.xlsx", rows), "Sheet", "¿Cuál es el FACTORP de la central 1 de Mesa La Paz?")
    assert first_row(got) == "Mesa La Paz"                                      # 이름 속 「1」 이 흔한데도 1점이면 「San Luis de la Paz 1」


def test_tied_rows_prefer_the_one_whose_own_line_also_matches(tmp_path):
    rows = [["Line", "", "Code", "2019"], [15, "Net exports of goods and services", "A019RC", -577290], [16, "    Exports", "B020RC", 2539391],
            [17, "        Goods", "A253RC", 1644755], [18, "        Services", "A646RC", 894635], [19, "    Imports", "B021RC", 3116681]]
    got = ts.lookup(xlsx(tmp_path / "exports.xlsx", rows), "Sheet", "What were US exports of services in 2019, in millions of current dollars?")
    assert first_row(got).startswith("18 ") and got["cells"][0]["value"] == "894635"   # 전엔 15 · 16 · 17 행(동점 · 앞 순서)만


def test_question_unit_picks_the_stacked_table_with_that_unit(tmp_path):
    rows = [["Renewable electricity capacity and generation"], ["Capacity (MW)", "2010 Q4", "2011 Q4"], ["Hydro", 188.5, 190.5], ["Wind", 400.25, 410.25], [],
            ["Generation (GWh)", "2010 Q4", "2011 Q4"], ["Hydro", 1236.95, 2015.19], ["Wind", 3000.5, 3100.5]]
    p = xlsx(tmp_path / "trend_d.xlsx", rows)
    assert len(ts.shapes(ts.sheets_of(p, "Sheet")["Sheet"])) == 2
    got = ts.lookup(p, "Sheet", "What was UK hydro electricity generation in the 4th quarter of 2010 (GWh)?", part=0)
    assert got["cells"][0]["row"] == "Hydro" and "1236.95" in [c["value"] for c in got["cells"]]  # 카드는 MW 표 · 질문 단위가 GWh
    assert "188.5" in [c["value"] for c in ts.lookup(p, "Sheet", "What is the hydro capacity?", part=0)["cells"]]  # 단위가 없으면 카드 표 그대로
