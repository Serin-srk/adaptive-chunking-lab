"""공개판 2단계 — 기본 AI 끔 · --ai · 엔진이 실험 파일을 안 읽음(함수 안 import 까지) · 임베딩 모델 바꾸기 · 재정렬 고르기 · AI 동시 호출 사용량 (모델 · 유료 호출 없이)."""
import ast
import inspect
import json
import subprocess
import sys
import threading
from argparse import Namespace
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ai  # noqa: E402
import batch  # noqa: E402
import pipeline  # noqa: E402
import search  # noqa: E402


def test_ai_is_off_by_default_and_one_switch_turns_it_on():
    a = Namespace(ai=False, scans=None, formulas=None, pictures=None, classify=None)
    ai.choose(a)
    assert (a.scans, a.formulas, a.pictures, a.classify) == ("none", "docling", "none", "rules")
    a = Namespace(ai=True, scans="none", formulas=None, pictures=None, classify=None)
    ai.choose(a)
    assert (a.scans, a.formulas, a.pictures, a.classify) == ("none", "claude", "claude", "vote")   # 따로 준 옵션이 이김
    d = {k: v.default for k, v in inspect.signature(pipeline.run).parameters.items()}
    assert (d["how_scans"], d["how_formulas"], d["how_pictures"], d["how_classify"]) == ("none", "docling", "none", "rules")   # 라이브러리로 불러도 무료


def test_engine_does_not_load_experiment_code():
    code = "import sys, pipeline, batch, search; print(sorted({'export_run', 'board'} & set(sys.modules)))"
    out = subprocess.run([sys.executable, "-c", code], cwd=SCRIPTS, capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"



EXPERIMENT = {"export_run", "board", "retrieval", "evidence", "picture_test"}  # 엔진이 기대던 실험 파일(2026-12-13 모두 뗌)


def engine_modules() -> set[str]:
    """pipeline · batch · search · store 에서 import 를 모두(함수 안 것까지) 따라간 모듈 — 파일 자신의 명령줄(__main__ 블록 · 맨 위 def main)만 뺌"""
    here = {p.stem: p for p in SCRIPTS.glob("*.py")}
    seen, todo = set(), ["pipeline", "batch", "search", "store"]
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        tree = ast.parse(here[m].read_text(encoding="utf-8"))
        cli = {id(n) for top in tree.body for n in ast.walk(top)
               if isinstance(top, ast.If) and "__main__" in ast.unparse(top.test) or isinstance(top, ast.FunctionDef) and top.name == "main"}
        for n in ast.walk(tree):
            names = [] if id(n) in cli else [a.name for a in n.names] if isinstance(n, ast.Import) \
                else [n.module] if isinstance(n, ast.ImportFrom) and n.module and not n.level else []
            todo += [x.split(".")[0] for x in names if x.split(".")[0] in here]
    return seen


def test_no_engine_file_imports_experiment_code_even_inside_functions():
    mods = engine_modules()
    assert len(mods) > 50 and {"ai", "picture_read", "structured", "tables"} <= mods   # 정말 끝까지 따라갔나
    assert not mods & EXPERIMENT, sorted(mods & EXPERIMENT)


def test_parallel_ai_calls_add_up_exactly(monkeypatch):
    def fake(r, png, prompt, key):
        if prompt.endswith("3"):
            raise RuntimeError("일부러 실패")
        return {"text": "", "stop": None, "in_tokens": 3, "out_tokens": 5}
    monkeypatch.setattr(ai, "CACHE", "off")
    monkeypatch.setattr(ai, "ask_company", fake)
    old = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)   # 스레드를 아주 자주 바꿔 잠금이 없으면 숫자가 어긋나게

    def work(t):
        for i in range(2000):
            try:
                ai.call("그림", b"", f"{t}-{i}", "k")
            except RuntimeError:
                pass
    try:
        ai.reset()
        threads = [threading.Thread(target=work, args=(t,)) for t in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
    finally:
        sys.setswitchinterval(old)
    u = ai.usage()["그림"]
    assert (u["calls"], u["failed"], u["cached"]) == (8 * 1800, 8 * 200, 0)
    assert (u["in_tokens"], u["out_tokens"]) == (3 * 8 * 1800, 5 * 8 * 1800)
    ai.reset()


def folder(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    rows = [{"id": i, "embed": w, "send": w, "tokens": 10, "pages": []} for i, w in enumerate(["apple", "bank"])]
    (out / "a.chunks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    np.save(out / "a.vectors.npy", np.zeros((2, 3), dtype=np.float32))     # 옛 모델(BGE-M3 — embed.json 없음)이 만든 벡터
    return out


def test_changing_embed_model_remakes_every_vector(tmp_path):
    out, calls = folder(tmp_path), []
    new = lambda texts: calls.append(texts) or np.ones((len(texts), 3))  # noqa: E731
    assert batch.embed_model(out) == pipeline.TOKENIZER                     # 기록 없음 = BGE-M3(옛 결과)
    batch.switch_model(out, "new/model", lambda: new)
    assert np.load(out / "a.vectors.npy").tolist() == [[1, 1, 1]] * 2 and batch.embed_model(out) == "new/model"
    batch.switch_model(out, "new/model", lambda: new)
    assert len(calls) == 1                                                  # 같은 모델이면 다시 안 만듦


def test_search_refuses_vectors_left_half_remade(tmp_path):
    out = folder(tmp_path)

    def broken(texts):
        raise RuntimeError("모델을 못 받음")
    with pytest.raises(RuntimeError):
        batch.switch_model(out, "new/model", lambda: broken)
    with pytest.raises(SystemExit, match="다시 만들다 멈췄습니다"):
        batch.embed_model(out)                                              # 옛 · 새 벡터가 섞였을 수 있음 — search 가 안 씀


def test_a_model_that_will_not_open_changes_nothing(tmp_path):
    out = folder(tmp_path)

    def cannot_open():
        raise OSError("모델 파일이 없음")
    with pytest.raises(OSError):
        batch.switch_model(out, "no/such-model", cannot_open)
    assert batch.embed_model(out) == pipeline.TOKENIZER and np.load(out / "a.vectors.npy").tolist() == [[0, 0, 0]] * 2   # 옛 벡터 · 기록 그대로 쓸 수 있음


def test_long_pieces_warn_when_the_chosen_model_reads_less(tmp_path, capsys):
    out = folder(tmp_path)

    class Small:
        model = Namespace(max_seq_length=5)

        def __call__(self, texts):
            return np.ones((len(texts), 3))
    batch.save_vectors(out / "a.chunks.jsonl", Small(), force=True)
    assert "조각 2개가 임베딩 모델 입력 한도 5토큰을 넘음" in capsys.readouterr().out


def test_rerank_reorders_only_the_top_thirty():
    doc = {"name": "d", "meta": {}, "around": None, "rows": [{"id": i, "embed": f"p{i}", "send": f"p{i}", "tokens": 10, "pages": []} for i in range(35)]}
    order = [(doc, i, 1 - i / 100) for i in range(35)]
    by_number = lambda q, texts: np.array([int(t[1:]) for t in texts])  # noqa: E731 — 번호가 클수록 높은 가짜 점수
    got = [i for _, i, _ in search.rerank_top(order, "q", by_number)]
    assert got == list(range(29, -1, -1)) + list(range(30, 35))             # 위 30개만 뒤집히고 31위부터는 그대로
    assert [h["id"] for h in search.assemble(order, query="q", scorer=by_number)] == got   # 조립이 다시 줄 세워도(코사인 ≤ 1) 재정렬 순서 그대로
    assert search.assemble(order, k=1, query="q")[0]["id"] == 0             # 기본은 재정렬 안 함
