"""검색용 글에 문서 제목 붙이기(S8) — 적응형으로 자른 PDF · 논문 아님에만 · 청크 파일은 그대로 · 이미 끝난 PDF 는 다시 · Chroma 도 새 벡터로"""
import json
import sys
from argparse import Namespace
from pathlib import Path

import numpy as np
from docling_core.types.doc import DocItemLabel, DoclingDocument

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import batch  # noqa: E402
import batch_plan  # noqa: E402
import search_title  # noqa: E402
import store  # noqa: E402

ROWS = [{"embed": "before any heading", "send": "before any heading", "tokens": 3, "headings": []},
        {"embed": "intro", "send": "intro", "tokens": 1, "headings": ["ACS712"]},
        {"embed": "5 V", "send": "5 V", "tokens": 2, "headings": ["ACS712", "Ratings"]}]


def doc(*heads):
    d = DoclingDocument(name="d")
    d.add_text(DocItemLabel.TEXT, "Allegro")
    for h in heads:
        d.add_heading(h)
    return d


def folder(tmp_path, title):
    chunks = tmp_path / "a.chunks.jsonl"
    chunks.write_text("".join(json.dumps(r) + "\n" for r in ROWS))
    (tmp_path / "a.meta.json").write_text(json.dumps({"method": "adaptive@v1"} | ({"search_title": title} if title else {})))
    return chunks


def test_only_adaptive_pdfs_that_are_not_papers_get_the_first_heading():
    d = doc(" ", "ACS712", "Ratings")
    assert search_title.pick(d, ".PDF", "adaptive@v1", "기타") == search_title.pick(d, ".pdf", "adaptive@v1", "재무") == "ACS712"
    assert search_title.pick(d, ".pdf", "adaptive@v1", "논문") is None
    assert search_title.pick(d, ".docx", "adaptive@v1", "기타") is None and search_title.pick(d, ".png", "adaptive@v1", "기타") is None
    assert search_title.pick(d, ".pdf", "fixed@256", "기타") is None and search_title.pick(doc(), ".pdf", "adaptive@v1", "기타") is None


def test_title_goes_into_the_vector_text_only(tmp_path):
    got = []
    embed = lambda texts: got.append(list(texts)) or np.ones((len(texts), 3))
    chunks = folder(tmp_path, "ACS712")
    before = chunks.read_bytes()
    batch.save_vectors(chunks, embed)
    assert got == [["before any heading", "ACS712 > intro", "ACS712 > Ratings > 5 V"]] and chunks.read_bytes() == before
    folder(tmp_path, None)                                                     # 옛 결과 · 다른 형식 — 예전과 같음
    batch.save_vectors(chunks, embed, force=True)
    assert got[1] == [r["embed"] for r in ROWS]


def test_the_length_warning_counts_the_title(tmp_path, capsys):
    class Small:
        model = Namespace(max_seq_length=5)

        def __call__(self, texts):
            return np.ones((len(texts), 3))
    batch.save_vectors(folder(tmp_path, None), Small(), force=True)
    assert "한도" not in capsys.readouterr().out
    batch.save_vectors(folder(tmp_path, "ACS712"), Small(), force=True)
    assert "조각 2개가 임베딩 모델 입력 한도 5토큰을 넘음" in capsys.readouterr().out


def test_pdfs_finished_before_titles_are_done_again(tmp_path):
    con, a = batch_plan.open_db(tmp_path), Namespace(method=None)
    for name, again in (("a.pdf", True), ("b.docx", False)):
        p = tmp_path / name
        p.write_bytes(name.encode())
        (tmp_path / f"{p.stem}.meta.json").write_text("{}")
        digest, method = batch_plan.plan(con, p, a, {}, {}, tmp_path)
        assert batch_plan.mark(con, p, status="끝") is None and batch_plan.plan(con, p, a, {}, {}, tmp_path) is None   # 끝난 것은 건너뜀
        batch_plan.mark(con, p, method=method.removesuffix("+제목"))             # 이 기능 전에 끝난 기록
        assert bool(batch_plan.plan(con, p, a, {}, {}, tmp_path)) == again


def test_chroma_takes_the_new_vectors_even_when_chunks_are_the_same(tmp_path):
    out, db = tmp_path / "out", tmp_path / "db"
    out.mkdir()
    row = {"tokens": 1, "headings": ["H"], "refs": [], "pages": [1], "pages_estimated": [], "doc_id": "a" * 64, "source": "loan.pdf", "format": "pdf",
           "method": "adaptive@v1", "labels": ["text"], "at": [0, 1], "ai_edited": False, "repaired": False, "loc": {}}
    (out / "loan.chunks.jsonl").write_text("".join(json.dumps(row | {"id": str(i), "embed": w, "send": w}) + "\n" for i, w in enumerate(("alpha", "beta"))))
    np.save(out / "loan.vectors.npy", np.eye(2, store.DIM, dtype=np.float32))
    meta = out / "loan.meta.json"
    meta.write_text(json.dumps({"method": "adaptive@v1", "expand": None}))
    assert store.sync(out, db)["넣음"] == 1 and store.sync(out, db)["그대로"] == 1
    meta.write_text(json.dumps({"method": "adaptive@v1", "expand": None, "search_title": "Loan"}))
    assert store.sync(out, db)["바꿈"] == 1 and store.sync(out, db)["그대로"] == 1
