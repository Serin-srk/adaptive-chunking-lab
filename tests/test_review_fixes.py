"""공개 전 검수(Codex R1 · 2026-12-13)에서 고친 것 — 지우면 빨개지는지 하나씩 (진짜 AI · Docling 없이)."""
import json
import sqlite3
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

import pytest

import ai
import batch
import convert_cache
import convert_docling
import export_result
import search
import settings
from test_batch import embed, fake_run, setup


def test_app_tasks_are_kept_per_command(tmp_path, monkeypatch):
    """④ 할 일 폴더는 명령(입력 파일 · 폴더)마다 — 다른 작업의 할 일을 세지 · 보이지 않음"""
    monkeypatch.setenv("CHUNKING_LAB_AI_APP", "1")
    ai.scope_tasks(tmp_path / "one")
    with pytest.raises(ai.Waiting):
        ai.call("그림", b"PNG", "q", "app")
    first = ai.tasks_dir()
    ai.scope_tasks(tmp_path / "two")
    assert ai.tasks_dir() != first and ai.app_pending() == 0      # 다른 명령은 앞 작업의 할 일을 안 셈
    ai.scope_tasks(tmp_path / "one")
    assert ai.tasks_dir() == first and ai.app_pending() == 1      # 같은 명령을 다시 돌리면 같은 폴더


def test_batch_redoes_documents_waiting_for_app_answers_and_changed_settings(tmp_path, monkeypatch):
    """⑨ AI 앱 답을 기다리던 문서 · 설정이 바뀐 문서 · 결과 파일이 사라진 문서는 다시"""
    src, calls, a = setup(tmp_path, monkeypatch)
    waiting = fake_run(calls)

    def run_waiting(path, ocr_lang, method, out, *rest, **kw):
        got = waiting(path, ocr_lang, method, out)
        meta = out / f"{path.stem}.meta.json"
        meta.write_text(json.dumps(json.loads(meta.read_text()) | {"ai_usage": {"그림": {"waiting": 1}}}))
        return got
    monkeypatch.setattr(batch.pipeline, "run", run_waiting)
    assert batch.run(src, a, embed)["끝"] == 3
    status = dict(sqlite3.connect(a.out / "jobs.sqlite").execute("SELECT path, status FROM jobs").fetchall())
    assert sorted(status.values()).count("AI 대기") == 3
    monkeypatch.setattr(batch.pipeline, "run", fake_run(calls))
    calls.clear()
    assert batch.run(src, a, embed)["끝"] == 3 and sorted(calls) == ["a.txt", "b.md", "x.pdf"]   # 답을 넣으려고 다시
    calls.clear()
    assert batch.run(src, a, embed)["끝"] == 0                                                     # 이제 끝 — 건너뜀
    a.ocr_lang = ["iso:ko"]
    assert batch.run(src, a, embed)["끝"] == 3                                                     # 결과를 바꾸는 설정이 바뀜
    calls.clear()
    (a.out / "a.meta.json").unlink()
    assert batch.run(src, a, embed)["끝"] == 1 and calls == ["a.txt"]                              # 결과 파일이 사라짐


def test_batch_skips_hidden_folders_and_its_own_output(tmp_path, monkeypatch):
    """⑬ 숨김 폴더 안 문서 · 입력 폴더 안에 둔 결과 폴더는 안 읽음"""
    src = tmp_path / "in"
    (src / ".git").mkdir(parents=True)
    (src / ".git" / "x.md").write_text("apple")
    (src / "out").mkdir()
    (src / "out" / "a.txt").write_text("apple")
    (src / "keep.md").write_text("apple")
    assert [p.name for p in batch.files(src, src / "out")] == ["keep.md"]


def test_same_name_documents_get_their_own_place_and_both_are_found(tmp_path, monkeypatch):
    """⑧ 보고서.pdf · 보고서.docx 처럼 이름이 같은 문서는 덮어쓰지 않고 · 검색도 둘 다 찾음"""
    src, calls, a = setup(tmp_path, monkeypatch)
    (src / "a.md").write_text("cat")                               # a.txt 와 이름이 같음
    batch.run(src, a, embed)
    docs = search.load(a.out)
    assert {d["key"] for d in docs if d["name"] == "a"} == {"a.txt/a", "a.md/a"}
    hits = search.search("cat apple", docs, embed)
    assert {(h["key"], tuple(h["pieces"])) for h in hits} >= {("a.txt/a", (0,)), ("a.md/a", (0,))}  # 둘 다 0번 조각 — 이름만으로 겹침을 가리면 하나가 빠짐


def test_a_document_that_changes_place_leaves_no_old_result(tmp_path, monkeypatch):
    """R2-1 같은 이름 문서가 나중에 생기거나 없어져 자리가 바뀌면 옛 자리 결과를 지움 — 남으면 검색에 같은 문서가 두 번 나옴"""
    src, calls, a = setup(tmp_path, monkeypatch)
    batch.run(src, a, embed)
    assert (a.out / "a.meta.json").is_file()
    (src / "a.md").write_text("cat")                               # 이제 a.txt 와 이름이 같은 문서가 생김
    batch.run(src, a, embed)
    assert sorted(d["key"] for d in search.load(a.out) if d["name"] == "a") == ["a.md/a", "a.txt/a"]
    assert not list(a.out.glob("a.*.*"))                           # 옛 자리 a.chunks.jsonl · a.meta.json … 없음
    (src / "a.md").unlink()                                        # 다시 혼자 — a.txt 는 원래 자리로
    batch.run(src, a, embed)
    assert (a.out / "a.meta.json").is_file() and not (a.out / "a.txt").exists()


def test_a_twin_added_later_takes_the_place_without_a_second_copy(tmp_path, monkeypatch):
    """R2-1 보고서.pdf 를 처리한 뒤 같은 내용 보고서.docx 를 넣으면 짝 중 하나만 처리 — 처리하는 쪽은 원래 자리 · 옛 PDF 결과는 지움(검색에 한 번만)"""
    src, calls, a = setup(tmp_path, monkeypatch)
    batch.run(src, a, embed)
    (src / "a.md").write_text("apple bank\n")                      # 같은 내용 짝(바이트는 다름 · 가짜 짝 판단: a.txt 를 건너뜀)
    pair = {"docx": src / "a.md", "pdf": src / "a.txt", "keep": "docx", "why": ["시험"]}
    monkeypatch.setattr(batch.source_pick, "pick", lambda every: {"pairs": [], "skip": {src / "a.txt": pair}, "use": {src / "a.md": pair}, "unread": {}})
    batch.run(src, a, embed)
    got = [d for d in search.load(a.out) if d["name"] == "a"]
    assert [d["key"] for d in got] == ["a"] and got[0]["meta"]["source"] == str(src / "a.md")
    before = len(calls)
    batch.run(src, a, embed)                                       # 셋째 실행 — 건너뛰는 짝(a.txt)의 옛 자리에 있는 것은 a.md 결과라 안 지움(지우면 매번 다시 처리)
    assert len(calls) == before and (a.out / "a.meta.json").is_file()


def test_one_result_folder_holds_one_input_folder(tmp_path, monkeypatch):
    """⑤ 다른 입력 폴더 결과가 섞여 검색 · 임베딩되지 않게 멈춤"""
    src, calls, a = setup(tmp_path, monkeypatch)
    batch.run(src, a, embed)
    other = tmp_path / "other"
    other.mkdir()
    (other / "z.txt").write_text("dog")
    with pytest.raises(SystemExit, match="다른 폴더"):
        batch.run(other, a, embed)


def test_batch_exits_with_failure_when_a_document_fails(tmp_path, monkeypatch):
    """⑬ 실패가 있으면 부른 프로그램도 알게(종료 코드 1)"""
    src = tmp_path / "in"
    src.mkdir()
    monkeypatch.setattr("sys.argv", ["batch.py", str(src), "--no-ai", "--out", str(tmp_path / "out"), "--embed", "none"])
    monkeypatch.setattr(batch, "run", lambda folder, a: {"끝": 1, "건너뜀": 0, "실패": 1})
    monkeypatch.setattr(batch.cache_trim, "trim_all", lambda: None)
    with pytest.raises(SystemExit) as e:
        batch.main()
    assert e.value.code == 1


@pytest.mark.parametrize("url, ok", [
    ("https://api.openai.com/v1", True), ("http://localhost:11434/v1", True), ("http://192.168.0.7:1234/v1", True),
    ("http://127.0.0.1:8000/v1", True), ("http://api.example.com/v1", False), ("https://", False),
    ("https://user:secret@api.example.com/v1", False), ("ftp://localhost/v1", False), ("http://localhost:abc/v1", False), (None, False)])
def test_ai_address_check(url, ok):
    """⑪ ② 외부는 https 만 · 서버 이름 필요 · 주소 안 비밀번호 거절 — 고를 때 · 저장 · 다시 읽을 때 같은 검사"""
    assert settings.url_ok({"ai": "url", "ai_url": url, "ai_model": "m"}) is ok


def test_settings_file_with_null_model_is_refused():
    settings.save({"lang": "en", "ai": "url", "ai_url": "https://api.openai.com/v1", "ai_model": None, "embed": "none"})
    with pytest.raises(SystemExit):
        settings.load()


@pytest.fixture
def two_servers():
    """첫 서버는 다른 서버로 옮기라고(302) 답함 · 둘째 서버는 받은 요청을 남김"""
    seen = []

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")
        do_POST = do_GET

        def log_message(self, *_):
            pass
    other = HTTPServer(("127.0.0.1", 0), Other)

    class Mover(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{other.server_port}/steal")
            self.end_headers()

        def log_message(self, *_):
            pass
    mover = HTTPServer(("127.0.0.1", 0), Mover)
    for s in (other, mover):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{mover.server_port}/v1", seen
    other.shutdown()
    mover.shutdown()


def test_key_does_not_follow_a_redirect(two_servers):
    """② 다른 주소로 옮기라는 답을 따라가지 않음 — 키 머리글이 그 주소로 안 감"""
    url, seen = two_servers
    r = {"회사": "url", "모델": "m", "effort": "-", "상한": 0, "주소": url}
    with pytest.raises(Exception):
        ai.ask_url(r, b"", "q", "sk-secret")
    assert seen == []


def test_answer_cut_by_the_length_limit_is_not_used_or_saved(tmp_path, monkeypatch):
    """⑫ 길이 한도로 잘린 답은 막힌 답처럼 — 쓰지도 캐시에 남기지도 않음"""
    monkeypatch.setattr(ai, "CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("CHUNKING_LAB_AI_URL", "http://unused")
    monkeypatch.setenv("CHUNKING_LAB_AI_MODEL", "m")
    monkeypatch.setattr(ai, "call_with_retry", lambda req, open_=None: {"choices": [{"message": {"content": "x^{2"}, "finish_reason": "length"}]})
    with pytest.raises(ai.Truncated):  # 잘림은 따로(스캔이 반씩 나눠 다시 묻게 — R4 #2)
        ai.call("수식", b"P", "q", "-")
    assert not list((tmp_path / "cache").rglob("*.json"))


def test_partial_conversion_is_not_cached(tmp_path, monkeypatch):
    """⑩ 일부 쪽만 변환된 문서는 캐시에 안 남김 — 다음 실행이 빠진 채로 다시 쓰지 않게"""
    monkeypatch.setattr(convert_cache, "CACHE", str(tmp_path / "cache"))
    f = tmp_path / "a.md"
    f.write_text("x")

    def convert(path, ocr_lang, headings=None):
        convert_docling.PARTIAL[:] = ["page 3: failed"]
        return "doc", 0.1, None
    convert_cache.cached(convert)(f, [])
    assert not list((tmp_path / "cache").glob("*.json"))
    convert_docling.PARTIAL.clear()


def test_export_keeps_same_name_documents_apart_and_never_deletes_other_folders(tmp_path):
    """⑥ 이름이 같은 다른 원본은 다른 폴더 · 내보내기가 만들지 않은 폴더는 안 지움 · 「..」 이름은 결과 폴더 밖으로 안 감"""
    root = tmp_path / "results"
    first = export_result.place(root, "보고서", "서울/보고서.pdf")
    (first / "run.json").write_text(json.dumps({"meta": {"source": "서울/보고서.pdf"}}))
    second = export_result.place(root, "보고서", "부산/보고서.pdf")
    assert second != first and (first / "run.json").exists()
    assert export_result.place(root, "보고서", "서울/보고서.pdf") == first           # 같은 원본은 같은 자리(다시 씀)
    (root / "mine").mkdir()
    (root / "mine" / "photo.jpg").write_text("x")
    assert export_result.place(root, "mine", "a.pdf") != root / "mine" and (root / "mine" / "photo.jpg").exists()
    (tmp_path / "run.json").write_text(json.dumps({"meta": {"source": "b.pdf"}}))  # 결과 폴더 위가 옛 내보내기 폴더처럼 보여도
    assert export_result.place(root, "..", "b.pdf").parent == root and (tmp_path / "run.json").exists()


def test_index_is_written_even_with_no_results(tmp_path):
    assert export_result.write_index(tmp_path / "new")["runs"] == []


def test_blocked_formula_answer_keeps_the_docling_text(monkeypatch):
    """⑯ 주소 AI 가 막은 답 → 그 수식은 Docling 글 그대로(최종 글까지)"""
    from types import SimpleNamespace as NS
    import formula_read as fr
    monkeypatch.setenv("CHUNKING_LAB_AI_URL", "http://unused")
    monkeypatch.setenv("CHUNKING_LAB_AI_MODEL", "m")
    monkeypatch.setattr(ai, "call_with_retry", lambda req, open_=None: {"choices": [{"message": {"content": "?"}, "finish_reason": "content_filter"}]})
    item = {"item": NS(text="x^2"), "page": 1, "index": 0, "root": 0, "box": (0, 0, 1, 1)}
    with pytest.raises(ai.Blocked):
        fr.read_job({"box": b"P"}, "", "-")
    fr.apply_readings([item], {(1, 0): None})                     # read_formulas 는 막힌 수식을 None 으로 넘김
    assert item["item"].text == "x^2"


def test_single_document_run_never_overwrites_a_same_name_file(tmp_path):
    """R2-7 pipeline 으로 하나씩 돌릴 때 같은 결과 폴더에 이름이 같은 다른 원본 결과가 있으면 멈춤 · 같은 원본은 다시 돌려도 됨"""
    import pipeline
    a, b = tmp_path / "a.txt", tmp_path / "b" / "a.txt"
    b.parent.mkdir()
    a.write_text("apple bank cat dog " * 20)
    b.write_text("other words here " * 20)
    out = tmp_path / "out"
    pipeline.run(a, ["iso:en"], "fixed@256", out)
    pipeline.run(a, ["iso:en"], "fixed@256", out)                     # 같은 원본 — 됨
    with pytest.raises(SystemExit, match="이름이 같은 다른 파일"):
        pipeline.run(b, ["iso:en"], "fixed@256", out)
    assert "apple" in (out / "a.chunks.jsonl").read_text()


def test_docling_partial_status_fills_the_warning_and_success_clears_it(tmp_path, monkeypatch):
    """R2-2 Docling 이 「일부 성공」을 돌려주면 PARTIAL 에 까닭 · 다 되면 비움(값을 채우는 줄 자체)"""
    from types import SimpleNamespace as NS
    status = {"now": convert_docling.ConversionStatus.PARTIAL_SUCCESS}

    class Fake:
        def __init__(self, **kw): pass
        def convert(self, src):
            return NS(has_timeout_errors=lambda: False, status=status["now"], document="doc",
                      errors=[NS(module_name="layout", error_message="page 3 failed")])
    monkeypatch.setattr(convert_docling, "DocumentConverter", Fake)
    f = tmp_path / "a.md"
    f.write_text("x")
    convert_docling.convert(f, [])
    assert convert_docling.PARTIAL == ["layout: page 3 failed"]
    status["now"] = convert_docling.ConversionStatus.SUCCESS
    convert_docling.convert(f, [])
    assert convert_docling.PARTIAL == []


def test_pipeline_warns_about_a_partial_conversion_only_for_that_document(tmp_path, monkeypatch):
    """R2-2 일부만 변환된 문서는 읽기 점검 경고 · 다음 문서에는 옛 경고가 안 남음(문서마다 비움)"""
    import pipeline
    f = tmp_path / "a.md"
    f.write_text("# Title\n\napple bank cat dog")
    real, got = pipeline.enrich.convert_upright, {}

    def partial(*a, **k):
        got["r"] = real(*a, **k)
        convert_docling.PARTIAL[:] = ["layout: page 3 failed"]
        return got["r"]
    monkeypatch.setattr(pipeline.enrich, "convert_upright", partial)
    meta = json.loads(pipeline.run(f, ["iso:en"], "fixed@256", tmp_path / "out").with_name("a.meta.json").read_text())
    assert "일부 쪽만 변환됨 — layout: page 3 failed" in meta["read_check"]
    monkeypatch.setattr(pipeline.enrich, "convert_upright", lambda *a, **k: got["r"])  # 변환 없이 같은 문서 — 옛 PARTIAL 이 남아 있으면 경고가 붙음
    meta = json.loads(pipeline.run(f, ["iso:en"], "fixed@256", tmp_path / "out").with_name("a.meta.json").read_text())
    assert not any("일부 쪽만" in w for w in meta["read_check"])
