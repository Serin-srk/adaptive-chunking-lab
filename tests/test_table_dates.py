"""날짜 · 시각 조건 조회(scripts/table_dates.py) · 여러 단 하위 항목 · 「N/E」 — 표 검색 2차 요구 3 ~ 6 (2026-12-01)"""
import csv
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import table_dates as td  # noqa: E402
import table_search as ts  # noqa: E402


def test_query_date_keys_in_many_spellings():
    k = td.query_keys
    assert k("at 12:00 Danish time on 21 December 2023") == {"2023-12-21T12"}
    assert k("precio a la hora 15 del 21 de diciembre de 2023") == {"2023-12-21T15"}
    assert k("buy price at 17:30 UTC on 3 August 2025") == {"2025-08-03T17:30"}
    assert k("on 31.12.2025") == {"2025-12-31"} and k("el 15/03/2024") == {"2024-03-15"}   # 일/월/해(plan 가정)
    assert k("December 21, 2023") == {"2023-12-21"} and k("en marzo de 2030") == {"2030-03"}
    assert k("2026년 3월") == {"2026-03"} and k("RPI 2019 OCT") == {"2019-10"} and k("in March 2024") == {"2024-03"}
    assert k("in 2025") == set() and k("Quarter 2 2026") == set()                           # 해만 · 분기는 열쇠 없음(낱말 맞춤)


def test_row_keys_join_hour_column_and_separate_parts():
    assert td.row_keys([("fecha", "2026-08-02"), ("hora", "7")]) == [("2026-08-02T07", "fecha · hora")]
    assert td.row_keys([("YEAR", "2024"), ("MO", "5"), ("DY", "10"), ("HR", "6")]) == [("2024-05-10T06", "YEAR · MO · DY · HR")]
    assert td.row_keys([("startTime", "2025-08-03T17:30:00Z")]) == [("2025-08-03T17:30", "startTime")]


def write_csv(path: Path, rows: list) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return path


def test_two_date_columns_show_both_matching_rows_with_column_names(tmp_path):
    rows = [["HourUTC", "HourDK", "PriceArea", "Exchange_MWh"]]
    for h in range(10, 15):
        rows.append([f"2023-12-21T{h - 1:02d}:00:00", f"2023-12-21T{h:02d}:00:00", "DK1", str(100 + h)])
    got = ts.lookup(write_csv(tmp_path / "e.csv", rows), "(CSV)", "exchange at 12:00 Danish time on 21 December 2023")
    assert "조건 조회(날짜 2023-12-21T12)" in got["text"]
    assert [c["value"] for c in got["cells"] if "Exchange" in c["column"]][:2] == ["112", "113"]            # 현지 12시 · UTC 12시 둘 다
    assert "[날짜 맞음: HourDK]" in got["text"] and "[날짜 맞음: HourUTC]" in got["text"]


def test_value_and_named_number_conditions_pick_the_row(tmp_path):
    rows = [["startTime", "settlementDate", "settlementPeriod", "dataProvider", "price"]]
    for p in range(1, 49):
        for prov in ("APXMIDP", "N2EXMIDP"):
            rows.append([f"2026-05-05T{(p - 1) // 2:02d}:{30 * ((p - 1) % 2):02d}:00Z", "2026-05-05", str(p), prov, f"{p}.{len(prov)}"])
    got = ts.lookup(write_csv(tmp_path / "m.csv", rows), "(CSV)", "What was the APXMIDP price in settlement period 34 on 5 May 2026?")
    assert got["cells"][0]["value"] == "34.7"                                                         # 기간 34 · APXMIDP(「5 May」 의 5 는 기간 5 에 안 맞음)


def test_question_without_a_date_keeps_word_matching(tmp_path):
    rows = [["Region", "Value"], ["North", "1"], ["South", "2"]]
    got = ts.lookup(write_csv(tmp_path / "w.csv", rows), "(CSV)", "value for South in 2025")
    assert "낱말 맞춤" in got["text"] and got["cells"][0]["value"] == "2"


def wide(path: Path) -> Path:
    """날짜가 열 머리 · 「N/E」 빈칸 · 세 단 하위 항목(앞 빈칸 깊이 — banxico 모양)"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["", "Tipo de cambio", "01/06/2020", "02/06/2020", "03/06/2020"])
    ws.append(["", " ● FIX", None, None, None])
    ws.append(["", "  ⚬ Liquidación", 21.1, 21.2, 21.3])
    ws.append(["", "  ⚬ Determinación", 21.4, "N/E", 21.6])
    ws.append(["", " ● Interbancario", None, None, None])
    ws.append(["", "  ⚬ Apertura", None, None, None])
    ws.append(["", "   ￭ Compra", 22.1, "N/E", 22.3])
    ws.append(["", "   ￭ Venta", 22.2, "N/E", 22.4])
    ws.append(["", "  ⚬ Cierre", None, None, None])
    ws.append(["", "   ￭ Compra", 23.1, "N/E", 23.3])
    ws.append(["", "   ￭ Venta", 23.2, "N/E", 23.4])
    wb.save(path)
    return path


def test_date_column_heads_and_three_level_sub_items(tmp_path):
    path = wide(tmp_path / "fx.xlsx")
    t = ts.catalog(path)[0]
    assert [c["name"] for c in t["columns"]] == ["01/06/2020", "02/06/2020", "03/06/2020"]          # 「N/E」 열도 값 열
    assert "● Interbancario ⚬ Cierre ￭ Compra" in t["labels"]
    got = ts.lookup(path, "Sheet", "tipo de cambio interbancario cierre compra el 03/06/2020")
    assert got["cells"][0] == {"cell": "Sheet!E10", "row": "● Interbancario ⚬ Cierre ￭ Compra", "column": "03/06/2020", "value": "23.3"}
