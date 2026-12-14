"""사용자가 고를 수 있는 청킹 방식 — 엔진 방식만(옛 비교 실험 방식은 막음 · 2026-12-11 사용자 「막아」)"""
import json
import sys

import pytest

import batch
import pipeline
import policy

OLD = ["hybrid@256", "parent_child@128", "semantic", "page", "sliding@256", "clause"]


@pytest.mark.parametrize("method", [None, "adaptive@v1", "layered@128", "fixed@256", "recursive@512", "mixed@128", "fixed@1024"])
def test_engine_methods_are_allowed(method):
    policy.allowed(method)


@pytest.mark.parametrize("method", OLD + ["fixed@300", "layered@256", "nope@256"])
def test_old_experiment_methods_and_odd_sizes_stop_with_the_allowed_list(method):
    with pytest.raises(SystemExit, match="고를 수 없는 청킹 방식.*adaptive@v1"):
        policy.allowed(method)


def test_policy_file_cannot_pick_an_old_method(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"default": "fixed@256", "files": [{"match": "*.pdf", "method": "semantic"}]}), encoding="utf-8")
    with pytest.raises(SystemExit, match="semantic"):
        policy.load(f)


@pytest.mark.parametrize("main", [pipeline.main, batch.main])
def test_command_lines_stop_before_any_work(monkeypatch, tmp_path, main):
    # 검사가 빠지면 진짜 처리가 돌지 않고 바로 빨갛게 — 2026-12-11 변이 시험에서 batch 가 저장소 폴더를 통째로 처리하기 시작했음
    monkeypatch.setattr(sys, "argv", ["x", str(tmp_path), "--method", "hybrid@256", "--out", str(tmp_path / "o")])
    monkeypatch.setattr("cache_trim.trim_all", lambda: None)  # 캐시 정리는 일이 아님 — 변환 · 파일 처리 전에 멈추는지만
    monkeypatch.setattr(pipeline, "run", lambda *a, **k: pytest.fail("방식 확인 전에 처리를 시작함"))
    with pytest.raises(SystemExit, match="고를 수 없는 청킹 방식"):
        main()
