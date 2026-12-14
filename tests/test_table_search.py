"""표 검색(table_search · tables 카드 · search 조회 — 2026-11-30): 시트 · 행 · 열 · 머리 · 셀 위치 · 단위 보존 · 카드 임베딩 · 판다스 조회 (모델 없이)."""
import json
import sys
from argparse import Namespace
from pathlib import Path

import numpy as np
import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import batch  # noqa: E402
import search  # noqa: E402
import table_search as ts  # noqa: E402
import tables  # noqa: E402


def workbook(path: Path) -> Path:
    """통계표 모양: 제목 · 단위 · 머리 3줄(가로 합침) · 빈 줄 · 해 아래 달 · 각주"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "1.전체"
    ws["A2"] = "1. 경제활동인구"
    ws["F4"] = "(단위: 천명)"
    ws["B5"], ws["D5"] = "15세 이상 인구", "고용률"
    ws["C6"] = "경제활동인구"
    ws["C7"], ws["D7"] = "취업자", "(%)"
    rows = [(2025, 100.0, 60.5, 61.0), ("2026. 9", 101.0, 61.2, 61.5), (10, 102.0, 62.3, 62.0)]
    for r, (label, a, b, c) in enumerate(rows, start=10):
        ws.cell(r, 1, label), ws.cell(r, 2, a), ws.cell(r, 3, b), ws.cell(r, 4, c)
    ws["A14"] = "주: 1) 취업자/15세이상인구×100"
    wb.save(path)
    return path


def test_catalog_keeps_header_units_labels_and_cells(tmp_path):
    t = ts.catalog(workbook(tmp_path / "w.xlsx"))[0]
    assert t["table"] and t["header_rows"] == [5, 6, 7] and t["data_rows"][0] == 10 and t["label_columns"] == ["A"]
    assert "(단위: 천명)" in t["units"] and t["title"] == ["1. 경제활동인구"]
    assert [c["letter"] for c in t["columns"]] == ["B", "C", "D"] and "취업자" in t["columns"][1]["name"]
    assert t["labels"] == ["2025", "2026. 9", "2026 10"]                      # 해 아래 달은 해를 붙임 · 각주 줄은 뺌


def test_lookup_returns_the_cell_with_its_address(tmp_path):
    path = workbook(tmp_path / "w.xlsx")
    got = ts.lookup(path, "1.전체", "2026년 10월 취업자는 몇 명?")
    first = got["cells"][0]
    assert first["cell"] == "1.전체!C12" and first["value"] == "62.3" and first["row"] == "2026 10"
    assert openpyxl.load_workbook(path)["1.전체"]["C12"].value == 62.3          # 주소가 원본 칸을 가리킴
    assert "(단위: 천명)" in got["text"] and "(C12)" in got["text"]
    f = ts.frame(path, "1.전체")
    assert f.loc[12, "행 이름"] == "2026 10" and float(f.loc[12, f.columns[3]]) == 62.3   # 계산은 판다스로(인덱스 = 엑셀 행)


def test_table_file_gets_cards_and_search_reads_cells(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    (src / "rates.csv").write_text("year,bank rate,inflation\n2024,5.25,2.5\n2025,4.75,3.0\n2026,4.00,2.1\n", encoding="utf-8")
    a = Namespace(ocr_lang=None, method=None, scans="none", formulas="docling", pictures="none", out=tmp_path / "out")
    embed = lambda texts: np.array([[float("bank" in t), float("rate" in t), 1e-6] for t in texts]) / 1.0  # noqa: E731
    assert batch.run(src, a, embed) == {"끝": 1, "건너뜀": 0, "실패": 0}
    meta = json.loads((a.out / "rates.meta.json").read_text(encoding="utf-8"))
    assert meta["expand"]["table_lookup"] and meta["plan"]["file_route"] == "표 목록(C1)" and meta["selection"]["rule"] == "C1"
    card = json.loads((a.out / "rates.chunks.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert card["kind"] == "table_card" and card["loc"]["sheets"] == ["(CSV)"] and (a.out / "rates.vectors.npy").exists()
    hits = search.search("bank rate in 2025", search.load(a.out), embed, k=1)
    assert hits[0]["cells"][0] == {"cell": "(CSV)!B3", "row": "2025", "column": "bank rate", "value": "4.75"}
    assert "4.75" in hits[0]["text"] and hits[0]["tokens"] == tables.count(hits[0]["text"])
    assert "열:" not in hits[0]["text"] and "rates.csv" in hits[0]["text"]          # 칸을 찾으면 카드 첫 줄 + 칸만(예산 아끼기)


def test_csv_with_note_lines_keeps_file_line_numbers(tmp_path):
    f = tmp_path / "price.csv"
    f.write_text("-BEGIN HEADER-\nsource note\n-END HEADER-\nhour,price\n1,10.5\n2,11.0\n", encoding="utf-8")
    got = ts.lookup(f, "(CSV)", "price at hour 2")
    assert got["cells"][0] == {"cell": "(CSV)!B6", "row": "2", "column": "price", "value": "11.0"}   # 6번째 줄 = 원본 파일 줄


def stacked(path: Path) -> Path:
    """한 시트에 표 둘(제목 · 머리 · 숫자) + 분류 번호 줄 · 코드 줄 · 해 없는 달 · 들여 쓴 하위 항목"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Main"
    rows = [["Fuel used (Mtoe)"], ["Fuel", 2024, 2025], ["Gas", 1.5, 2.5], ["Coal", 3.5, 4.5], [],
            ["Electricity generated (TWh)"], ["Fuel", 2024, 2025], ["Gas", 10.5, 20.5], ["Renewables", 30.5, 40.5], ["  of which wind", 7.5, 8.5]]
    for r in rows:
        ws.append(r)
    ws2 = wb.create_sheet("Index")
    for r in [["aggregate", 0, 1], ["cdid", "L522", "L523"], ["name", "ALL ITEMS", "FOOD"], ["2025", 99.1, 98.2], ["Nov", 100.1, 101.2], ["Dec", 102.1, 103.2]]:
        ws2.append(r)
    wb.save(path)
    return path


def test_stacked_tables_get_their_own_header_card_and_lookup(tmp_path):
    path = stacked(tmp_path / "s.xlsx")
    cat = [t for t in ts.catalog(path) if t["sheet"] == "Main"]
    assert [t["part"] for t in cat] == [0, 1] and cat[1]["header_rows"] == [7] and cat[1]["title"] == ["Electricity generated (TWh)"]
    assert "(TWh)" in cat[1]["units"] and "(표 2)" in ts.card_text("s.xlsx", cat[1])
    got = ts.lookup(path, "Main", "How much electricity did gas generate in 2025?", part=1)
    assert got["cells"][0] == {"cell": "Main!C8", "row": "Gas", "column": "2025", "value": "20.5"}     # 둘째 표의 칸(첫 표 2.5 가 아님)
    assert ts.labels(*(lambda df: (df, ts.shapes(df)[1]))(ts.sheets_of(path, "Main")["Main"]))[-1] == "Renewables of which wind"   # 하위 항목은 상위 이름을 앞에


def test_code_rows_are_header_and_month_names_match_numbers(tmp_path):
    path = stacked(tmp_path / "s.xlsx")
    t = next(t for t in ts.catalog(path) if t["sheet"] == "Index")
    assert t["header_rows"] == [1, 2, 3] and t["data_rows"][0] == 4                   # 분류 번호 줄(0 · 1)은 데이터가 아님
    assert "FOOD" in t["columns"][1]["name"] and "L523" in t["columns"][1]["name"] and t["labels"] == ["2025", "2025 Nov", "2025 Dec"]
    got = ts.lookup(path, "Index", "FOOD index in November 2025")
    assert got["cells"][0]["cell"] == "Index!C5" and got["cells"][0]["value"] == "101.2"
    assert ts.words("March 2024") == ts.words("2024-03") and ts.words("CPIH (2015=100) in 2022") == {"cpih", "in", "2022"}


def test_table_without_number_rows_still_gets_a_card(tmp_path):
    f = tmp_path / "hourly.csv"
    f.write_text("HourUTC,PriceArea,Exchange\n2023-01-01T00:00,DK1,\n2023-01-01T01:00,DK1,5.5\n2023-01-01T02:00,DK1,6.5\n", encoding="utf-8")
    t = ts.catalog(f)[0]
    assert t["table"] and t["labels"][1] == "2023-01-01T01:00 DK1" and [c["name"] for c in t["columns"]] == ["HourUTC", "PriceArea", "Exchange"]
    got = ts.lookup(f, "(CSV)", "Exchange at 2023-01-01T02:00")
    assert {"cell": "(CSV)!C4", "row": "2023-01-01T02:00 DK1", "column": "Exchange", "value": "6.5"} in got["cells"]


def test_card_lists_at_most_card_cols_columns():
    t = {"sheet": "S", "title": [], "units": [], "labels": [], "columns": [{"name": f"c{i}"} for i in range(ts.CARD_COLS + 5)]}
    assert "외 5열" in ts.card_text("f.xlsx", t) and f"c{ts.CARD_COLS}" not in ts.card_text("f.xlsx", t)


def test_same_depth_siblings_are_not_children():
    import pandas as pd
    df = pd.DataFrame([["name", "2024 Jan", "2024 Feb"], [" CPIH (overall index)", 1.5, 2.5], [" 01 Food", 3.5, 4.5], ["   01.1 Bread", 5.5, 6.5]], dtype=object)
    assert ts.labels(df, ts.shapes(df)[0]) == ["CPIH (overall index)", "01 Food", "01 Food 01.1 Bread"]   # 형제는 그대로 · 더 깊은 줄만 상위 이름을 앞에


def test_word_matching_handles_abbreviations_plurals_and_short_words():
    assert "iva" in ts.words("2.2 - I.V.A") and "irpf" in ts.words("I.R.P.F.") and ts.words("31.12.2025") == ts.words("31 de diciembre de 2025") - {"de"} and "2.2" in ts.words("2.2")
    q = "¿Cuál es el total del presupuesto actualizado de gastos en 2026?"
    flat = q.lower()
    assert ts.score(ts.words(q), flat, "2026 Presupuestos Actualizados A") == 3                 # 2026 · 복수형 둘
    assert ts.score(ts.words(q), flat, "Porcentajes de ejecución 2026 B/A") == 1               # 「de」 · 「a」 는 안 셈
    assert ts.score(ts.words("2026년 근로소득은?"), "2026년 근로소득은?", "근로소득") == 1


def test_row_with_only_no_data_marks_is_not_a_new_header(tmp_path):
    rows = [["Line", "", "Code", "2020", "2021"], [11, "Equipment", "Y033RL", -20.7, 9.1], [12, "Intellectual property products", "Y001RL", 0.8, 4.2],
            [13, "Residential", "A011RL", -38.1, 10.7], [14, "Change in private inventories", "ZZZZZZ", ".....", "....."],
            [15, "Net exports of goods and services", "ZZZZZZ", ".....", "....."], [16, "    Exports", "A020RL", -17.3, 6.5], [17, "        Goods", "A253RL", -17.9, 7.7]]
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(tmp_path / "t10101.xlsx")
    df = ts.sheets_of(tmp_path / "t10101.xlsx", "Sheet")["Sheet"]
    found = ts.shapes(df)
    assert len(found) == 1                                                        # 전엔 14 · 15 행을 새 표 머리로 봐 둘로 쪼갬
    assert "17 Net exports of goods and services Exports Goods A253RL" in ts.labels(df, found[0])
