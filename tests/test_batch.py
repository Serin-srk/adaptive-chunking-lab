"""폴더 통째 처리 · 검색 — 기록 · 건너뛰기 · 재시도 · 실패 계속 · 순위 · 앞뒤 붙이기 · 예산 (Docling · 모델 없이)."""
import json
import sqlite3
import sys
from argparse import Namespace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import batch  # noqa: E402
import search  # noqa: E402

VOCAB = ["apple", "bank", "cat", "dog"]


def embed(texts):
    """낱말 있음 · 없음 벡터(정규화) — 같은 낱말이면 점수가 높음"""
    out = np.array([[float(w in t) for w in VOCAB] for t in texts]) + 1e-6
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def fake_run(calls, fail=()):
    def run(path, ocr_lang, method, out, *rest, **kw):  # kw: user_policy(Router · 2026-11-30)
        calls.append(path.name)
        if path.name in fail:
            raise SystemExit("PDF 는 OCR 언어를 정해 주세요")
        out.mkdir(parents=True, exist_ok=True)
        rows = [{"id": i, "embed": w, "send": w, "tokens": 10, "pages": [i + 1]} for i, w in enumerate(path.read_text().split())]
        (out / f"{path.stem}.chunks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (out / f"{path.stem}.meta.json").write_text(json.dumps({"source": str(path), "method": method, "chunks": len(rows), "expand": None}))  # source 는 진짜 pipeline 처럼
        return out / f"{path.stem}.chunks.jsonl"
    return run


def setup(tmp_path, monkeypatch, fail=()):
    src = tmp_path / "in"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("apple bank")
    (src / "sub" / "b.md").write_text("cat dog")
    (src / "sub" / "same.txt").write_text("apple bank")          # a.txt 와 같은 내용
    (src / "x.pdf").write_text("bank")
    (src / "~$lock.docx").write_text("x")
    (src / "note.exe").write_text("x")
    calls = []
    monkeypatch.setattr(batch.pipeline, "run", fake_run(calls, fail))
    return src, calls, Namespace(ocr_lang=None, method="fixed@256", scans="none", formulas="docling", pictures="none", out=tmp_path / "out")


def test_folder_is_processed_once_logged_and_resumed(tmp_path, monkeypatch):
    src, calls, a = setup(tmp_path, monkeypatch, fail={"x.pdf"})
    assert batch.run(src, a, embed) == {"끝": 2, "건너뜀": 1, "실패": 1}       # same.txt 는 같은 내용 · x.pdf 는 실패해도 계속
    assert sorted(calls) == ["a.txt", "b.md", "x.pdf"]                          # 잠금 파일 · 모르는 확장자는 안 봄
    rows = dict(sqlite3.connect(a.out / "jobs.sqlite").execute("SELECT path, status FROM jobs").fetchall())
    assert {Path(p).name: s for p, s in rows.items()} == {"a.txt": "끝", "b.md": "끝", "same.txt": "건너뜀", "x.pdf": "실패"}
    assert (a.out / "sub" / "b.vectors.npy").exists() and len(np.load(a.out / "a.vectors.npy")) == 2
    calls.clear()
    monkeypatch.setattr(batch.pipeline, "run", fake_run(calls))                 # 이번엔 x.pdf 가 됨
    assert batch.run(src, a, embed) == {"끝": 1, "건너뜀": 3, "실패": 0} and calls == ["x.pdf"]   # 끝난 것은 다시 안 함


def test_search_ranks_expands_neighbours_and_keeps_the_budget(tmp_path, monkeypatch):
    src, _, a = setup(tmp_path, monkeypatch)
    batch.run(src, a, embed)
    docs = search.load(a.out)
    hits = search.search("dog", docs, embed, k=2)
    assert hits[0]["doc"] == "b" and hits[0]["text"] == "dog" and hits[0]["pages"] == [2]
    for d in docs:                                                              # 섞음처럼 앞뒤 한 조각
        d["meta"]["expand"] = {"neighbors": 1}
    assert search.search("dog", docs, embed, k=1)[0]["text"] == "cat\ndog"
    assert [h["doc"] for h in search.search("dog", docs, embed, k=5, budget=15)] == ["x"]   # 20토큰 묶음은 건너뛰고 10토큰 조각 하나만
    assert search.search("dog", docs, embed, k=5, budget=5) == []
    assert search.search("dog", [], embed) == []


def test_csv_is_listed_as_a_table_not_chunked(tmp_path, monkeypatch):
    src, calls, a = setup(tmp_path, monkeypatch)
    (src / "sub" / "price.csv").write_text("-BEGIN HEADER-\nsource note\n-END HEADER-\nhour,price\n1,10.5\n2,11.0\n3,9.5\n")
    assert batch.run(src, a, embed)["끝"] == 4                                  # a.txt · b.md · x.pdf · price.csv
    assert "price.csv" not in calls                                             # 청킹(파이프라인)에 안 넣음
    info = json.loads((a.out / "sub" / "price.table.json").read_text())
    assert (info["skipped_lines"], info["rows"], [c["name"] for c in info["columns"]]) == (3, 3, ["hour", "price"])
    assert batch.tables.read(src / "sub" / "price.csv")["price"].sum() == 31.0  # 질문 때 pandas 로 바로
    row = sqlite3.connect(a.out / "jobs.sqlite").execute("SELECT status, method, used, chunks FROM jobs WHERE path LIKE '%price.csv'").fetchone()
    assert row == ("끝", "table", "table", 1)                                    # 2026-11-30: 표 카드 1장(자르지는 않음)
    price = next(d for d in search.load(a.out) if d["name"] == "price")         # 표 카드로 검색에 나옴 — 찾으면 판다스로 칸을 꺼냄
    assert price["meta"]["expand"]["table_lookup"] and price["rows"][0]["kind"] == "table_card"
    assert batch.run(src, a, embed)["건너뜀"] == 5                              # 다시 돌리면 표도 건너뜀


def test_big_excel_is_a_table_small_or_broken_excel_is_chunked(tmp_path, monkeypatch):
    import pandas as pd
    src, calls, a = setup(tmp_path, monkeypatch)
    pd.DataFrame({"hour": range(6), "price": range(6)}).to_excel(src / "data.xlsx", index=False)   # 채운 칸 14
    pd.DataFrame({"field": ["name"]}).to_excel(src / "form.xlsx", index=False)                      # 채운 칸 2
    (src / "broken.xlsx").write_text("not a zip")
    monkeypatch.setattr(batch.tables, "BIG", 10)
    batch.run(src, a, embed)
    assert "data.xlsx" not in calls and {"form.xlsx", "broken.xlsx"} <= set(calls)
    info = json.loads((a.out / "data.table.json").read_text())
    assert [(s["rows"], [c["name"] for c in s["columns"]]) for s in info["sheets"]] == [(7, ["0", "1"])]   # 머리 줄 없이 읽어 7줄


def layered_folder(tmp_path, with_units=True):
    """두 층 결과 흉내: 조각 0 · 1 = 단위 0(글), 조각 2 = 단위 1(같은 절)"""
    out = tmp_path / "out"
    out.mkdir(parents=True)
    rows = [{"id": i, "embed": w, "send": w, "tokens": 10, "pages": [], "unit": u, "section": 0}
            for i, (w, u) in enumerate([("apple", 0), ("cat", 0), ("dog", 1)])]
    units = [{"id": 0, "kind": "text", "section": 0, "pieces": [0, 1], "links": {"prev": None, "next": 1, "defines": None}},
             {"id": 1, "kind": "text", "section": 0, "pieces": [2], "links": {"prev": 0, "next": None, "defines": None}}]
    (out / "d.chunks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (out / "d.meta.json").write_text(json.dumps({"expand": {"assemble": "layered", "units": "d.units.jsonl"}}))
    np.save(out / "d.vectors.npy", embed([r["embed"] for r in rows]))
    if with_units:
        (out / "d.units.jsonl").write_text("".join(json.dumps(u) + "\n" for u in units))
    return out


def test_search_assembles_two_layer_units(tmp_path, capsys):
    hit = search.search("cat", search.load(layered_folder(tmp_path)), embed, k=1)[0]
    assert hit["text"] == "apple\ncat\ndog" and hit["tokens"] == 30          # 단위 통째(조각 0 · 1) + 같은 절 채우기(조각 2)
    hit = search.search("cat", search.load(layered_folder(tmp_path / "old", with_units=False)), embed, k=1)[0]
    assert hit["text"] == "cat" and "단위 파일이 없음" in capsys.readouterr().out   # 옛 결과 · 지운 단위 파일: 조각 하나만 · 경고


def test_embedding_failure_fails_only_that_file_and_originals_stay_untouched(tmp_path, monkeypatch):
    """2026-11-30 안정성 S2 실패 주입: 임베딩이 한 파일에서 깨져도 그 파일만 「실패」(다른 모델 벡터로 대체하지 않음) · 다시 돌리면 그것만 ·
    처리 내내 원본 파일은 바이트 · 수정 시각 그대로"""
    import hashlib
    src, calls, a = setup(tmp_path, monkeypatch)
    before = {p: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in src.rglob("*") if p.is_file()}
    broken = lambda texts: (_ for _ in ()).throw(MemoryError("벡터 만들다 깨짐")) if "cat" in texts else embed(texts)  # noqa: E731
    count = batch.run(src, a, embed=broken)
    assert count["실패"] == 1 and count["끝"] == 2
    row = sqlite3.connect(a.out / "jobs.sqlite").execute("SELECT path, error FROM jobs WHERE status='실패'").fetchone()
    assert row[0].endswith("b.md") and row[1].startswith("임베딩 MemoryError")
    calls.clear()
    assert batch.run(src, a, embed=embed)["끝"] == 1 and calls == ["b.md"]
    assert before == {p: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in src.rglob("*") if p.is_file()}
