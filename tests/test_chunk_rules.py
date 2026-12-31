"""적응형 자르기(A3 · adaptive-v1) — 한 문서 안 블록 종류별 규칙 · 크기가 실제로 달라짐 · 본문을 다 덮음 · 두 층과 같은 모양"""
import copy

import pytest

import block_check
import chunk_rules as cr
import content_policy as cp
import layered
import rules
import strategies as strat
import strategies_layered as sl
from test_content_blocks import TABLE, run


def table(rows: int, cell: str) -> str:
    return "\n".join(["| a | b |", "|---|---|"] + [f"| {cell} {i} | {i} |" for i in range(rows)])


def cut(r, clause_doc=False):
    return cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), clause_doc)


def covered(r, out):
    return [round(layered.coverage(r["source_text"], r["elements"], out[k]), 4) for k in ("pieces", "units")]


def test_one_document_uses_different_rules_and_covers_all_text():
    r = run(("title", "규정"), ("text", "짧은 문장이다. " * 40), ("section_header", "1. 표"), ("table", TABLE), ("section_header", "2. 목록"),
            ("list_item", "가. 하나"), ("list_item", "나. 둘"), ("section_header", "3. 식"), ("text", "다음 식을 쓴다:"), ("formula", "y = ax + b"),
            ("text", "Where: a 는 기울기"), ("section_header", "4. 조문"), ("text", "제1조(목적) 이 규정은 목적을 정한다."), ("list_item", "① 첫째 항."))
    out = cut(r)
    assert {p["rule"] for p in out["pieces"]} == {"K11", "K12", "K13", "K14", "K16"} and covered(r, out) == [1.0, 1.0]
    assert sorted(j for u in out["units"] for j in u["pieces"]) == list(range(len(out["pieces"])))       # 두 층과 같은 모양
    assert all(set(u["links"]) == {"prev", "next", "defines"} for u in out["units"])
    formula = next(u for u in out["units"] if u["rule"] == "K16")
    assert "다음 식을 쓴다" in formula["text"] and "Where" in formula["text"]                               # 앞 문단 + 수식 + 뒤 설명
    table_unit = next(u for u in out["units"] if u["rule"] == "K14")
    assert table_unit["text"].startswith("# 1. 표") or "1. 표" in table_unit["text"]                        # 제목만 있으면 다음 단위 앞에


def test_text_piece_size_follows_sentence_length():
    short = cut(run(("text", "짧다. " * 120)))
    long = cut(run(("text", ("이 문장은 여러 조건과 예외를 길게 나열하면서 하나의 규범적 내용을 설명하는 아주 긴 문장으로 쉼표가 많고, " * 4 + ". ") * 2)))
    assert {p["piece_size"] for p in short["pieces"]} == {128} and len(short["pieces"]) > len(short["units"])
    assert {p["piece_size"] for p in long["pieces"]} == {256} and len(long["pieces"]) == len(long["units"])
    told = cp.cut(run(("text", ("이 문장은 여러 조건과 예외를 길게 나열하면서 하나의 규범적 내용을 설명하는 아주 긴 문장으로 쉼표가 많고, " * 4 + ". ") * 2)) | {"meta": {}},
                  "adaptive-v1", sl.tools(), content={"text": {"piece": 128}})
    assert {p["piece_size"] for p in told["pieces"]} == {128} and len(told["pieces"]) > len(told["units"])            # 사용자 조각 크기가 긴 문장 규칙보다 먼저


@pytest.mark.parametrize("cell, size", [("1", 256), ("가나다라 " * 30, 1024), ("항목 이름 " * 6, 512)])
def test_table_row_group_size_follows_row_length(cell, size):
    r = run(("caption", "표 9"), ("table", table(80, cell)))
    out = cut(r)
    assert {p["piece_size"] for p in out["pieces"]} == {size} and len(out["pieces"]) > 1 and covered(r, out)[0] >= 0.99
    assert all(p["text"].startswith("표 9") and "| a | b |" in p["text"] for p in out["pieces"])             # 캡션 · 머리 반복


def test_small_table_is_one_piece():
    out = cut(run(("table", TABLE)))
    assert len(out["pieces"]) == 1 and out["pieces"][0]["piece_size"] == 512


def test_long_clause_splits_on_parts_and_repeats_the_article_head():
    items = [("text", "제7조(임원)")] + [("list_item", f"{i}. " + "임원은 다음 사항을 지켜야 하며 위반하면 해임할 수 있다. " * 12) for i in range(1, 9)]
    r = run(*items)
    out = cut(r)
    assert len(out["units"]) > 1 and all(u["rule"] == "K12" for u in out["units"]) and covered(r, out) == [1.0, 1.0]
    assert all(p["text"].startswith("제7조(임원)") for p in out["pieces"])                                   # 짧은 조 머리도 안 빠짐(R1)
    assert all(p["tokens"] <= cr.CLAUSE_PIECE + 40 for p in out["pieces"])


def test_clause_inside_table_makes_one_mixed_unit():
    r = run(("text", "제2조(요금) 요금은 아래 표와 같다."), ("table", TABLE), ("list_item", "① 요금은 매월 낸다."))
    out = cut(r)
    assert [u["rule"] for u in out["units"]] == ["K17"] and {p["kind"] for p in out["pieces"]} == {"text", "table"}


def test_adaptive_is_a_selectable_candidate_mode_only():
    assert strat.one_strategy(None, "adaptive@v1")["method"]["label"].startswith("적응형")
    with pytest.raises(KeyError):
        strat.one_strategy(None, "adaptive@v2")
    assert cp.POLICIES["adaptive-v1"]["status"] == "검증 완료" and rules.BY_ID["K18"]["auto"]  # 2026-12-02 A7 통과 · 사용자 승인으로 기본(전체 모드만 자동)
    assert {i: rules.BY_ID[f"K{i}"]["status"] for i in range(11, 19)} == {11: "후보", 12: "검증 완료", 13: "후보", 14: "검증 완료", 15: "검증 완료", 16: "후보", 17: "후보", 18: "검증 완료"}  # A7 · V-F3(표 2026-12-09) 통과 종류만
    assert not any(rules.BY_ID[f"K{i}"]["auto"] for i in range(11, 18)) and not rules.BY_ID["K19"]["auto"]  # 개별 콘텐츠 규칙은 따로 자동 아님


def test_heading_followed_by_subheading_is_not_a_piece_of_its_own():
    r = run(("section_header", "1. 총칙", 1), ("section_header", "1.1 목적", 2), ("text", "이 규정은 목적을 정한다."), ("section_header", "부록", 1))
    out = cut(r)
    assert [p["content_kind"] for p in out["pieces"]] == ["text", "heading"] and covered(r, out) == [1.0, 1.0]
    assert out["pieces"][0]["text"].startswith("# 1. 총칙") or out["pieces"][0]["text"].startswith("1. 총칙")   # 앞 절 제목이 다음 단위 앞에 · 끝에 남은 제목만 따로


def test_policy_file_content_overrides_a_kind_in_adaptive_only():
    r = run(("text", "짧은 문장이다. " * 40), ("caption", "표 9"), ("table", table(80, "항목 이름 " * 6)))
    fixed = cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"table": "fixed@256"})
    tab = [p for p in fixed["pieces"] if p["content_kind"] == "table"]
    assert {p["rule"] for p in tab} == {"사용자 지정(fixed@256)"} and {p["piece_size"] for p in tab} == {256} and covered(r, fixed)[0] >= 0.99
    items = run(*[("list_item", f"{i}. " + "항목 설명 문장이다 " * 15) for i in range(12)])
    lst = cp.cut(items | {"meta": {}}, "adaptive-v1", sl.tools(), content={"list": "fixed@256"})
    assert lst["content"]["checks"]["failed"].get("경계") and not lst["content"]["checks"]["fixed"]                  # 사용자 지정은 구조 경고로 다시 안 자름
    assert {p["rule"] for p in lst["pieces"]} == {"사용자 지정(fixed@256)"}
    assert {p["rule"] for p in fixed["pieces"] if p["content_kind"] == "text"} == {"K11"}                         # 다른 종류는 정책 규칙 그대로
    as_text = cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"table": "text"})
    assert {p["rule"] for p in as_text["pieces"] if p["content_kind"] == "table"} == {"사용자 지정(text)"}
    base = cp.cut(r | {"meta": {}}, "layered-v1", sl.tools())
    told = cp.cut(r | {"meta": {}}, "layered-v1", sl.tools(), content={"table": "fixed@256"})
    assert [p["text"] for p in told["pieces"]] == [p["text"] for p in base["pieces"]]                            # 기본 두 층은 안 따름
    assert told["content"]["user_content"]["followed"] is False and "adaptive@v1" in told["content"]["user_content"]["why"]


def test_every_block_gets_a_decision_record():
    r = run(("title", "규정"), ("text", "짧은 문장이다. " * 40), ("table", TABLE), ("text", "제1조(목적) 이 규정은 목적을 정한다."), ("list_item", "① 첫째 항."))
    out = cut(r)
    rec = {d["kind"]: d for d in out["blocks"]}
    assert len(out["blocks"]) == sum(out["content"]["blocks"].values()) and all(d["pieces"] for d in out["blocks"])
    assert rec["table"]["rules"] == [{"rule": "K14", "status": "검증 완료"}] and rec["table"]["source"] == "정책 adaptive-v1"
    assert rec["clause"]["rules"][0]["rule"] == "K12" and rec["clause"]["units"] and rec["clause"]["refs"]


def kinds_of(out, kind):
    return [p for p in out["pieces"] if p["content_kind"] == kind]


def test_policy_file_sizes_change_each_kind_and_are_recorded():
    """정책 파일 content 의 크기(unit · piece) — 그 종류만 그 크기로 · 기록 · 다른 종류는 그대로 · 블록 검사도 그 크기로"""
    r = run(("text", "짧은 문장이다. " * 120), ("caption", "표 9"), ("table", table(80, "항목 이름 " * 6)),
            *[("list_item", f"{i}. " + "항목 설명 문장이다 " * 8) for i in range(10)])
    base = cut(r)
    told = cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"text": {"unit": 512, "piece": 256}, "table": {"piece": 1024}, "list": {"piece": 256}})
    assert {p["piece_size"] for p in kinds_of(base, "table")} == {512} and {p["piece_size"] for p in kinds_of(told, "table")} == {1024}
    text = [p for p in told["pieces"] if p["rule"] == "K11"]
    assert {(p["unit_size"], p["piece_size"]) for p in text} == {(512, 256)} and all(p["tokens"] <= 256 + 40 for p in text)
    assert len(text) < len([p for p in base["pieces"] if p["rule"] == "K11"])                                    # 큰 조각 → 수가 줄어듦
    assert {p["piece_size"] for p in told["pieces"] if p["rule"] == "K13"} == {256}
    assert covered(r, told) == [1.0, 1.0] and not told["content"]["checks"]["failed"]                             # 사용자 크기 기준으로 검사 통과
    rec = {d["kind"]: d for d in told["blocks"]}
    assert rec["table"]["piece_size"] == [1024] and rec["table"]["source"].startswith("사용자 정책 파일 content")
    only = cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"table": {"piece": 1024}})
    assert [p["text"] for p in only["pieces"] if p["content_kind"] != "table"] == [p["text"] for p in base["pieces"] if p["content_kind"] != "table"]


def test_policy_file_text_method_with_sizes_and_bigger_fixed_windows():
    r = run(("caption", "표 9"), ("table", table(80, "항목 이름 " * 6)), ("formula", "y = ax + b"), ("text", "Where: a 는 기울기"))
    as_text = cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"table": {"method": "text", "unit": 1024, "piece": 512}})
    tab = kinds_of(as_text, "table")
    assert {p["rule"] for p in tab} == {"사용자 지정(text)"} and {(p["unit_size"], p["piece_size"]) for p in tab} == {(1024, 512)}
    win = cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"table": "fixed@512", "formula": {"unit": 128}})
    tab = kinds_of(win, "table")
    assert {p["piece_size"] for p in tab} == {512} and all(p["tokens"] <= 512 + 2 for p in tab) and covered(r, win)[0] >= 0.99
    assert {u["unit_size"] for u in win["units"] if u["rule"] == "K16"} == {128}


def test_policy_file_sizes_for_clause_figure_and_mixed():
    items = [("text", "제7조(임원)")] + [("list_item", f"{i}. " + "임원은 다음 사항을 지켜야 하며 위반하면 해임할 수 있다. " * 6) for i in range(1, 9)]
    r = run(("picture", "막대 그림은 해마다 늘어난 값을 보여 준다. " * 30), *items, ("text", "제8조(요금) 요금은 아래 표와 같다."), ("table", TABLE),
            ("list_item", "① 요금은 매월 낸다."))
    base, told = cut(r), cp.cut(r | {"meta": {}}, "adaptive-v1", sl.tools(), content={"clause": {"unit": 512, "piece": 128}, "figure": {"piece": 128}, "mixed": {"unit": 512}})
    by = lambda out, rule: [u for u in out["units"] if u["rule"] == rule]  # noqa: E731
    assert {u["unit_size"] for u in by(told, "K12")} == {512} and len(by(told, "K12")) > len(by(base, "K12"))
    assert all(p["tokens"] <= 128 + 40 for p in told["pieces"] if p["rule"] == "K12") and all(p["text"].startswith("제7조(임원)") for p in told["pieces"] if p["rule"] == "K12")
    fig = [p for p in told["pieces"] if p["rule"] == "K15"]
    assert {p["piece_size"] for p in fig} == {128} and len(fig) > len([p for p in base["pieces"] if p["rule"] == "K15"])
    assert {u["unit_size"] for u in by(told, "K17")} == {512} and covered(r, told) == [1.0, 1.0]


def test_big_mixed_block_units_hold_every_piece_they_own():
    """큰 복합(조항 안 표)의 표 뒤 글 묶음 — 조각에 반복한 조 머리도 단위 자리 안(조각 refs ⊆ 단위 refs · R10 「두 층 관계」 실측)"""
    long = "요금은 다음 기준에 따라 정하며 예외는 위원회가 따로 정한다. " * 10
    r = run(("text", "제2조(요금)"), *[("list_item", f"{i}. {long}") for i in range(1, 4)], ("table", table(30, "항목 이름 " * 3)),
            *[("list_item", f"{i}. {long}") for i in range(4, 8)])
    out = cut(r)
    assert {u["rule"] for u in out["units"]} == {"K17"} and len(out["units"]) > 2
    assert all(set(out["pieces"][j]["refs"]) <= set(u["refs"]) for u in out["units"] for j in u["pieces"])
    assert covered(r, out) == [1.0, 1.0]


@pytest.mark.parametrize("rows", [3, 80])
def test_caption_after_table_keeps_positions_forward(rows):
    """A7 진단 R27 · R31 — 표 뒤 캡션을 앞에 붙이면 자리(at)가 거꾸로(시작 > 끝) 되어 근거를 못 찾았음"""
    r = run(("table", table(rows, "항목 이름 " * 6)), ("caption", "표 1 보완방안"), ("text", "뒤 문단."))
    out = cut(r)
    tab = [p for p in out["pieces"] if p["kind"] == "table"]
    assert tab and all(p["text"].startswith("표 1") for p in tab)                                    # 캡션은 그대로 앞에
    assert all(not p.get("at") or p["at"][0] <= p["at"][1] for p in out["pieces"] + out["units"])


@pytest.mark.parametrize("rows", [3, 80])
def test_caption_already_in_table_text_is_not_added_again(rows):
    """2026-12-10 — Docling 표 글(export_to_markdown)은 캡션을 첫 줄에 담고 캡션 요소도 표 뒤에 따로 냄(T16 · T8 · R27 실측) → 조각에 두 번이었음"""
    cap = "【표 1】 여름철 평균기온"
    r = run(("table", cap + "\n\n" + table(rows, "항목 이름 " * 6)), ("caption", cap), ("text", "뒤 문단."))
    out = cut(r)
    tab = [p for p in out["pieces"] if p["kind"] == "table"]
    assert tab and all(p["text"].count(cap) == 1 and p["text"].startswith(cap) for p in tab)           # 한 번 · 맨 앞
    assert all(u["text"].count(cap) == 1 for u in out["units"] if u["content_kind"] == "table")
    assert covered(r, out) == [1.0, 1.0]                                                              # 표 글 안에 있는 캡션은 빠진 글 아님


def test_repeated_page_header_is_not_widened_in_adaptive_only():
    """A7 진단 R26 · R2C3 — 쪽마다 반복되는 짧은 글이 같은 절 이웃 글까지 넓혀져 2,000 예산을 차지했음"""
    body = [("text", f"{i}번째 긴 문단입니다. " * 30) for i in range(3)]
    r = run(("section_header", "1. 본문"), *[x for b in body for x in (b, ("picture", "2025 통계연보"))])
    out = cut(r)
    around = layered.assembler(out["units"], out["pieces"])
    rep = [i for i, p in enumerate(out["pieces"]) if p["text"].strip() == "2025 통계연보"]
    assert len(rep) == 3 and all(around(i) == [i] for i in rep) and covered(r, out)[0] == 1.0        # 넓히지 않음 · 지우지 않음
    assert not any(u.get("repeat") for u in cp.cut(r | {"meta": {}}, "layered-v1", sl.tools())["units"])  # 두 층은 그대로


def test_list_pieces_repeat_the_lead_in_sentence():
    r = run(("text", "During 2022/23, in each category there were:"), *[("list_item", f"{n} deaths of kind number {n} " * 3) for n in range(30)])
    out = cut(r)
    lists = [p for p in out["pieces"] if p["rule"] == "K13"]
    assert len(lists) > 1 and all(p["text"].startswith("During 2022/23") for p in lists) and covered(r, out) == [1.0, 1.0]   # 목록 머리 반복(plan.md 3-2)
    alone = cut(run(("list_item", "가. 하나"), ("list_item", "나. 둘")))
    assert [p["text"] for p in alone["pieces"]] == ["가. 하나\n\n나. 둘"]                                                  # 앞 글이 없으면 그대로
    title = cut(run(("text", "Escenario 3 Importación"), ("list_item", "가. 하나"), ("list_item", "나. 둘")))
    assert [p["text"] for p in title["pieces"] if p["rule"] == "K13"] == ["가. 하나\n\n나. 둘"]                            # 쌍점으로 안 끝나는 앞 글(슬라이드 제목)은 안 붙임


def test_adaptive_survives_text_outside_the_body_at_the_end():
    """마지막 요소가 본문 밖 날짜여도 두 층으로 넘어가지 않고 적응형으로 다 자름 — 고치기 전 head_of 의 IndexError"""
    r = run(("text", "1. First term."), ("text", "2. Second term."), ("text", ""))
    r["elements"][2]["text"] = "30 May 2019"
    assert covered(r, cut(r, clause_doc=True)) == [1.0, 1.0]


# 나눈 표의 구역 줄 · 각주(2026-12-31 · 댓글 「시간표에서 S = 학교 가는 날만」) — 조각만 봐도 그 행이 어느 요일 · 표시가 무슨 뜻인지 남게
LEGEND = "S Runs on school days only."


def timetable(days, rows: int = 40) -> str:
    """구역 줄 = 병합 칸(Docling 은 같은 글을 칸마다 되풀이) · 행마다 자기 요일을 적어 두어 틀린 구역 줄을 잡음"""
    body = [ln for d, say in days for ln in [f"| {say} | {say} | {say} |"] + [f"| stop {i} of {d} | 08:{i:02d} | 16:{i:02d} S |" for i in range(rows)]]
    return "\n".join(["| Stop | first | last |", "|---|---|---|"] + body)


def headings_of(piece: dict, days) -> list[tuple[str, str | None]]:
    """조각의 행마다 (진짜 요일, 바로 위 구역 줄의 요일 | None)"""
    out, now = [], None
    for ln in piece["text"].splitlines():
        now = next((d for d, say in days if ln == f"| {say} | {say} | {say} |"), now)
        out += [(ln.split(" of ")[1].split(" |")[0], now)] if ln.startswith("| stop") else []
    return out


def test_split_table_pieces_keep_their_section_row_and_short_note():
    days = [("weekday", "Monday to Friday"), ("saturday", "Saturday"), ("sunday", "Sunday")]
    r = run(("table", timetable(days)), ("footnote", LEGEND))
    out = cut(r)
    assert len(out["pieces"]) > 3 and covered(r, out)[0] >= 0.99 and not out["content"]["checks"]["failed"]
    assert all(real == seen for p in out["pieces"] for real, seen in headings_of(p, days))
    assert all(p["text"].count(LEGEND) == 1 for p in out["pieces"])
    assert all(p["tokens"] <= p["piece_size"] for p in out["pieces"])                                      # 붙인 몫도 크기에 셈


def test_long_section_row_is_not_replaced_by_an_earlier_one():
    days = [("weekday", "Monday to Friday"), ("saturday", "Saturday service with a very long explanation " * 12)]
    out = cut(run(("table", timetable(days))))
    seen = [x for p in out["pieces"] for x in headings_of(p, days)]
    assert {now for real, now in seen if real == "saturday"} == {"saturday", None}                          # 긴 줄은 안 붙임 · 앞 구역(평일)을 대신 붙이지도 않음
    assert {now for real, now in seen if real == "weekday"} == {"weekday"}


def test_long_note_stays_on_the_last_piece_only():
    note = "Note: " + "services may change without notice during works. " * 30
    out = cut(run(("table", timetable([("weekday", "Monday to Friday")], 90)), ("footnote", note)))
    assert [note.strip() in p["text"] for p in out["pieces"]] == [False] * (len(out["pieces"]) - 1) + [True]


def test_recut_table_keeps_section_row_and_note_too():
    days = [("weekday", "Monday to Friday"), ("saturday", "Saturday")]
    r, tools = run(("table", timetable(days)), ("footnote", LEGEND)) | {"meta": {}}, sl.tools()
    out = cp.cut(copy.deepcopy(r), "adaptive-v1", tools)
    out["pieces"][0]["text"] = "엉뚱한 글"                                                                   # 위치 검사를 깨서 다시 자르게 함(K19)
    block_check.check(r, out, tools, rechunk=True)
    assert {p["rule"] for p in out["pieces"]} == {"K19"}
    assert all(real == seen for p in out["pieces"] for real, seen in headings_of(p, days)) and all(LEGEND in p["text"] for p in out["pieces"])


def test_piece_that_starts_with_a_section_row_does_not_get_the_previous_one():
    src = timetable([("weekday", "Monday to Friday"), ("saturday", "Saturday")], 5)
    rows = cr.table_rows(src, 0, len(src), lambda s: s.count("\n") + 1, 8)                                  # 머리 2줄 + 6줄 → 둘째 묶음이 바로 「Saturday」 로 시작
    assert [r["text"].splitlines()[2].split(" |")[0] for r in rows] == ["| Monday to Friday", "| Saturday"] and "Monday" not in rows[1]["text"]
