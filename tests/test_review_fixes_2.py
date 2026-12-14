"""공개 전 검수(R1 ~ R4 · 2026-12-13 ~ 14)에서 고친 것 둘째 묶음 — test_review_fixes.py 가 300줄을 넘어 나눔(R4 #21)."""
import json

import pytest  # noqa: F401

import ai
import batch
import convert_cache
import convert_docling
import export_result
import search
from test_batch import embed, fake_run, setup  # noqa: F401


def test_export_stops_when_the_fingerprint_folder_is_not_an_export(tmp_path):
    """R2-2 「이름-지문」 자리에 내보내기가 만들지 않은 폴더가 있으면 지우지 않고 멈춤"""
    import hashlib
    root = tmp_path / "results"
    first = export_result.place(root, "보고서", "서울/보고서.pdf")
    (first / "run.json").write_text(json.dumps({"meta": {"source": "서울/보고서.pdf"}}))
    mine = root / f"보고서-{hashlib.sha256('부산/보고서.pdf'.encode()).hexdigest()[:8]}"
    mine.mkdir()
    (mine / "photo.jpg").write_text("x")
    with pytest.raises(SystemExit, match="지우지 않습니다"):
        export_result.place(root, "보고서", "부산/보고서.pdf")
    assert (mine / "photo.jpg").exists()


def test_both_commands_keep_app_tasks_per_target(tmp_path, monkeypatch):
    """R2-2 batch · pipeline 명령이 할 일 폴더를 그 대상(폴더 · 파일)으로 나눔(scope_tasks 를 부름)"""
    import os
    import sys
    import pipeline
    f = tmp_path / "one.txt"
    f.write_text("apple bank cat dog " * 20)
    monkeypatch.setattr(sys, "argv", ["pipeline.py", str(f), "--out", str(tmp_path / "pout"), "--method", "fixed@256", "--ocr-lang", "iso:en"])
    pipeline.main()                                                # 진짜 pipeline 먼저(아래 setup 이 pipeline.run 을 가짜로 바꿈)
    assert os.environ["CHUNKING_LAB_APP_SCOPE"].startswith("one.txt-")
    src, calls, a = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["batch.py", str(src), "--out", str(tmp_path / "bout"), "--embed", "none"])
    batch.main()
    assert os.environ["CHUNKING_LAB_APP_SCOPE"].startswith("in-")


def test_old_research_command_stops_with_one_line_when_the_lab_module_is_missing(monkeypatch):
    """R2-4 공개판에 없는 실험실 모듈(retrieval · picture_test)을 부르는 옛 명령은 「모듈 없음」 오류 대신 한 줄로 멈춤 · 안에서 다른 것이 없으면 그대로 오류"""
    import sys
    import messages
    monkeypatch.setitem(sys.modules, "retrieval", None)               # 없는 모듈처럼
    with pytest.raises(SystemExit, match="retrieval.py"):
        messages.lab_only("retrieval")
    assert messages.lab_only("json").dumps(1) == "1"
    with pytest.raises(ModuleNotFoundError):
        messages.lab_only("no_such_module_xyz.inner")


def test_cache_hit_clears_an_earlier_partial_warning(tmp_path, monkeypatch):
    """R2-8 같은 문서 안 앞 변환이 일부만 됐어도 캐시에서 꺼낸(다 된) 변환에는 「일부 쪽만」 경고가 안 남음"""
    monkeypatch.setattr(convert_cache, "CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(convert_cache.DoclingDocument, "model_validate", staticmethod(lambda d: d))
    f = tmp_path / "a.md"
    f.write_text("x")

    class Doc:
        def export_to_dict(self): return {"x": 1}
    convert_cache.cached(lambda path, ocr_lang, headings=None: (Doc(), 0.1, None))(f, [])   # 다 된 변환 — 캐시에 남음
    convert_docling.PARTIAL[:] = ["page 3: failed"]                                         # 앞 변환(누운 쪽 전)의 경고
    convert_cache.cached(lambda *a, **k: pytest.fail("캐시를 써야 함"))(f, [])
    assert convert_docling.PARTIAL == []


def test_search_line_names_the_document_with_its_place(tmp_path, monkeypatch, capsys):
    """R2-7 검색 결과 줄에는 결과 폴더 안 자리(key) — 이름이 같은 두 문서가 같은 줄처럼 보이지 않게"""
    import sys
    src, calls, a = setup(tmp_path, monkeypatch)
    (src / "a.md").write_text("cat")
    batch.run(src, a, embed)
    monkeypatch.setattr(batch, "embed_model", lambda out: "fake")
    monkeypatch.setattr("embedder.Embedder", lambda model: embed)
    monkeypatch.setattr(sys, "argv", ["search.py", "cat apple", "--out", str(a.out)])
    search.main()
    got = capsys.readouterr().out
    assert "a.txt/a ·" in got and "a.md/a ·" in got


def test_a_document_named_like_a_small_excels_side_cards_gets_its_own_folder(tmp_path):
    """보고서.tables.md 와 보고서.xlsx(옆 카드 보고서.tables.*)가 같은 자리면 서로 지우지 않게 각자 폴더로(R4 #4)"""
    from batch_plan import out_dirs
    src, out = tmp_path / "in", tmp_path / "out"
    docs = [src / "보고서.tables.md", src / "보고서.xlsx", src / "다른.md"]
    got = out_dirs(src, docs, out)
    assert got[docs[0]] == out / "보고서.tables.md" and got[docs[1]] == out / "보고서.xlsx" and got[docs[2]] == out


def test_redo_problems_also_redoes_old_results_whose_meta_shows_ai_misses(tmp_path, monkeypatch):
    """R4 #11 — 문제 기록이 생기기 전 결과(jobs 의 problems 비어 있음)도 meta 사용량에 AI 실패가 있으면 --redo-problems 로 다시"""
    src, calls, a = setup(tmp_path, monkeypatch)
    assert batch.run(src, a, embed)["끝"] == 3
    meta = a.out / "a.meta.json"
    meta.write_text(json.dumps(json.loads(meta.read_text()) | {"ai_usage": {"분류": {"failed": 1}}}))  # 옛 결과 — problems 칸은 빈 채
    calls.clear()
    assert batch.run(src, a, embed)["끝"] == 0                     # --redo-problems 없으면 그대로
    a.redo_problems = True
    assert batch.run(src, a, embed)["끝"] == 1 and calls == ["a.txt"]


def test_results_of_documents_removed_from_the_input_folder_leave_search(tmp_path, monkeypatch, capsys):
    """R4 #14 — 입력에서 지운 문서의 결과는 지움(검색 · 새 모델로 다시 임베딩에 안 섞임) · 같은 내용을 새 이름으로 옮기면 새 이름을 처리"""
    src, calls, a = setup(tmp_path, monkeypatch)
    assert batch.run(src, a, embed)["끝"] == 3
    (src / "sub" / "b.md").unlink()
    (src / "a.txt").rename(src / "c.txt")
    calls.clear()
    got = batch.run(src, a, embed)
    assert "2" in capsys.readouterr().out and not (a.out / "sub" / "b.meta.json").exists() and not (a.out / "a.chunks.jsonl").exists()
    assert sorted(calls) == ["c.txt"] and got["끝"] == 1
    assert sorted(d["name"] for d in search.load(a.out)) == ["c", "x"]


def test_result_screen_names_the_embedding_model_that_made_the_vectors(tmp_path):
    """R4 #17 — 화면 · 검색 칸의 임베딩 모델은 결과 폴더의 embed.json(batch) · 없고 벡터도 없으면 「안 함」 · none 이면 「없음」"""
    import result_search
    sub = tmp_path / "out" / "sub"
    sub.mkdir(parents=True)
    m = sub / "a.meta.json"
    assert result_search.model_of(m).startswith("안 함")
    (sub / "a.vectors.npy").write_bytes(b"")
    assert result_search.model_of(m) == "BAAI/bge-m3"                          # 기록 없는 옛 결과
    (tmp_path / "out" / "embed.json").write_text('{"model": "intfloat/e5-small"}')
    assert result_search.model_of(m) == "intfloat/e5-small"
    (tmp_path / "out" / "embed.json").write_text('{"model": "none"}')
    assert result_search.model_of(m).startswith("없음")
