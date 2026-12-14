"""블록 정책 엔진(A2) — layered-v1 은 지금 두 층과 조각 · 단위가 같고, 조각마다 블록 · 종류 · 크기 · 규칙이 붙음"""
import copy

import content_policy as cp
import layered
import strategies_layered as sl
from test_content_blocks import TABLE, run


def sample():
    return run(("title", "보고서"), ("text", "첫 문단은 조금 길게 씁니다. " * 30), ("caption", "표 1. 값"), ("table", TABLE),
               ("text", "다음 식을 쓴다:"), ("formula", "y = ax + b"), ("text", "Where: a 는 기울기"), ("section_header", "2. 목록"),
               ("list_item", "가. 하나"), ("list_item", "나. 둘"), ("section_header", "3. 규칙"),
               ("text", "제1조(목적) 이 규칙은 목적을 정한다."), ("text", "제2조(정의) 용어는 다음과 같다."))  # 제목으로 절을 나눔 — 두 층 수식 묶음은 같은 절 뒤 글을 384까지 끌어옴


def strip(items):
    return [{k: v for k, v in x.items() if k not in cp.MARKS} for x in items]


def test_layered_v1_is_the_current_two_layer_output_plus_marks():
    r, tools = sample() | {"meta": {}}, sl.tools()
    old, new = layered.build(copy.deepcopy(r), *tools), cp.cut(copy.deepcopy(r), "layered-v1", tools)
    assert strip(new["pieces"]) == old["pieces"] and strip(new["units"]) == old["units"]
    assert new["content"]["policy"] == "layered-v1" and new["content"]["status"] == "검증 완료"


def test_pieces_carry_block_kind_size_and_rule():
    new = cp.cut(sample() | {"meta": {}}, "layered-v1", sl.tools())
    by_kind = {p["kind"]: p for p in new["pieces"]}
    formula, table = by_kind["formula"], by_kind["table"]
    assert formula["content_kind"] == "formula" and formula["rule"] == "K6" and formula["piece_size"] == 384   # 앞 글이 붙은 수식 묶음도 수식
    assert table["content_kind"] == "table" and table["unit_size"] is None and table["piece_size"] == 512
    kinds = {p["content_kind"] for p in new["pieces"]}
    assert {"clause", "list"} <= kinds and all(p["blocks"] for p in new["pieces"])
    assert new["content"]["blocks"]["clause"] == 2 and set(new["content"]["rows"]) == set(new["content"]["blocks"])


def test_every_policy_covers_every_block_kind_with_one_cutter():
    for p in cp.POLICIES.values():
        assert set(p["rows"]) == set(cp.content_blocks.KINDS) and len({r["cutter"] for r in p["rows"].values()}) == 1
