"""Chroma 색인(선택 · 조각 E) — batch 결과 폴더(JSONL · vectors.npy · meta)를 비추는 벡터 DB. 진짜 원본은 파일이고 Chroma 는 지워도 다시 만듦.

실행: uv run python scripts/store.py sync <결과 폴더> [--db <Chroma 폴더>]   (기본 <결과 폴더>/chroma)
      uv run python scripts/store.py remove <doc_key> --db <폴더> · stats --db <폴더>
- 임베딩은 우리 BGE-M3 벡터(.vectors.npy)만 — 컬렉션은 늘 embedding_function=None 으로 엶(Chroma 기본 모델 금지 · 글로 묻는 질의는 막힘)
- 판 바꾸기: 새 run 을 다 넣은 뒤 목록표(manifest.sqlite)를 바꾸고 옛 run 을 지움 · 실패하면 새 run 을 지우고 목록표 그대로(옛 판으로 검색)
- 지움: 결과 폴더에서 청크 파일이 사라졌거나 jobs.sqlite 의 원본 파일이 모두 없어진 문서(폴더는 읽히는데 파일이 없을 때만 —
  폴더가 없거나 못 읽으면 「접근 불가」로 이력만 · 결과 폴더가 비었거나 없으면 지우지 않고 멈춤)
스키마 · ID: store_schema.py · 내부 기록
"""
import argparse
import hashlib
import json
import os
import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path

import numpy as np

import search_title
import store_schema as sch
from messages import t

ROOT = Path(__file__).resolve().parent.parent
NAME = "chunks-v1"
EMBED_MODEL = "BAAI/bge-m3"  # pipeline.TOKENIZER 와 같은 모델(embedder.Embedder)
DIM = 1024
HNSW = {"space": "cosine", "ef_construction": 200, "ef_search": 200}  # 기본(100)은 101문서 291질문에서 1위가 Exact 와 96.9~98.3% 같음 → 200 에서 100%(내부 기록) · 만들 때만 정해짐
TABLES = ("CREATE TABLE IF NOT EXISTS docs (doc_key TEXT PRIMARY KEY, doc_id TEXT, run_id TEXT, method TEXT, chunks INTEGER, "
          "meta_file TEXT, source_path TEXT, updated TEXT)",
          "CREATE TABLE IF NOT EXISTS history (doc_key TEXT, run_id TEXT, action TEXT, at TEXT, note TEXT)")


def open_store(db: Path):
    """(컬렉션, 목록표) — 컬렉션 설정(스키마 · 모델 · 차원 · cosine)이 다르면 멈춤"""
    import chromadb
    from chromadb.config import Settings
    db.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(db), settings=Settings(anonymized_telemetry=False))
    want = {"schema": sch.SCHEMA, "embed_model": EMBED_MODEL, "dim": DIM}
    col = client.get_or_create_collection(NAME, embedding_function=None, configuration={"hnsw": HNSW}, metadata=want)
    have = {k: (col.metadata or {}).get(k) for k in want} | {k: (col.configuration_json.get("hnsw") or {}).get(k) for k in HNSW}
    if have != want | HNSW:
        raise SystemExit(t("chroma_differs", have=have, want=want | HNSW))
    con = sqlite3.connect(db / "manifest.sqlite")
    for sql in TABLES:
        con.execute(sql)
    return col, con


def log(con, key: str, run: str | None, action: str, note: str = "") -> None:
    con.execute("INSERT INTO history VALUES (?, ?, ?, ?, ?)", (key, run, action, datetime.now().isoformat(timespec="seconds"), note[:500]))
    con.commit()


def docs_in(out: Path) -> dict[str, Path]:
    """{doc_key: chunks 파일} — 결과 폴더의 청크 파일(Chroma 폴더 · 숨김 폴더는 뺌)"""
    return {sch.doc_key(out, c): c for c in sorted(out.rglob("*" + sch.SUFFIX)) if not any(p.startswith(".") for p in c.relative_to(out).parts)}


def vectors(chunks: Path, rows: list[dict], embed) -> np.ndarray:
    """저장한 BGE-M3 벡터를 그대로(다시 안 만듦) — 없거나 수가 다르면 batch 와 같은 함수로 만들고 npy 로 남김"""
    path = chunks.with_name(chunks.name.replace(sch.SUFFIX, ".vectors.npy"))
    if not path.exists() or len(np.load(path)) != len(rows):
        if embed is None:
            raise ValueError(f"벡터 파일이 없거나 청크 수와 다름: {path.name}")
        import batch
        batch.save_vectors(chunks, embed())
    v = np.load(path)
    if len(rows) and v.shape[1] != DIM:
        raise ValueError(f"벡터 차원 {v.shape[1]} ≠ {DIM}(BGE-M3) — {path.name}")
    return v


def old_rows(rows: list[dict], chunks: Path) -> list[dict]:
    """2026-11-28 전 결과(청크 줄에 doc_id · source · format · method 가 없음)는 meta.json 에서 채움 — doc_id 는 원본 파일 sha256
    (원본이 없으면 청크 파일 sha256 · 「chunks:」 앞붙임) · 채운 줄은 메타 doc_fields = meta"""
    if "doc_id" in rows[0]:
        return rows
    meta = json.loads(chunks.with_name(chunks.name.replace(sch.SUFFIX, ".meta.json")).read_text(encoding="utf-8"))
    src = ROOT / meta["source"]
    digest = hashlib.sha256(src.read_bytes()).hexdigest() if src.is_file() else "chunks:" + hashlib.sha256(chunks.read_bytes()).hexdigest()
    fields = {"doc_id": digest, "source": unicodedata.normalize("NFC", Path(meta["source"]).name), "format": Path(meta["source"]).suffix.lower().lstrip("."),
              "method": meta["method"], "doc_fields": "meta"}
    return [fields | r for r in rows]


def put(col, con, out: Path, key: str, chunks: Path, embed=None) -> str:
    """한 문서를 색인에 — 「그대로」 · 「같은 내용」 · 「넣음」 · 「바꿈」(실패는 예외 · 목록표 그대로)"""
    raw = chunks.read_bytes()
    rows = [json.loads(x) for x in raw.decode("utf-8").splitlines() if x.strip()]
    if not rows:
        return "빈 문서"
    rows = old_rows(rows, chunks)
    doc_id, method = rows[0]["doc_id"], rows[0]["method"]
    run = sch.run_id(doc_id, method, EMBED_MODEL, raw + (search_title.saved(chunks) or "").encode())  # 청크가 같아도 제목을 붙여 벡터가 바뀌면 새 판(S8)
    live = con.execute("SELECT run_id FROM docs WHERE doc_key=?", (key,)).fetchone()
    if live and live[0] == run:
        return "그대로"
    twin = con.execute("SELECT doc_key FROM docs WHERE doc_id=? AND method=? AND doc_key<>?", (doc_id, method, key)).fetchone()
    if twin:
        log(con, key, run, "같은 내용 건너뜀", f"{twin[0]} 에 이미 있음")
        return "같은 내용"
    vec, meta_file = vectors(chunks, rows, embed), str(chunks.relative_to(out)).replace(sch.SUFFIX, ".meta.json")
    write_run(col, con, key, run, rows, vec, meta_file)
    con.execute("INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(doc_key) DO UPDATE SET doc_id=excluded.doc_id, run_id=excluded.run_id, "
                "method=excluded.method, chunks=excluded.chunks, meta_file=excluded.meta_file, updated=excluded.updated",
                (key, doc_id, run, method, len(rows), meta_file, None, datetime.now().isoformat(timespec="seconds")))
    con.commit()
    log(con, key, run, "바꿈" if live else "넣음", f"옛 판 {live[0]}" if live else "")
    if live:
        drop_run(col, con, key, live[0])
    return "바꿈" if live else "넣음"


def write_run(col, con, key: str, run: str, rows: list[dict], vec: np.ndarray, meta_file: str) -> None:
    """새 판을 묶음마다 넣음 — 실패하면 넣은 것을 걷고 예외(목록표는 안 바꿈)"""
    ids = [sch.chunk_id(run, i) for i in range(len(rows))]
    try:
        step = col._client.get_max_batch_size()
        for s in range(0, len(rows), step):
            col.upsert(ids=ids[s:s + step], embeddings=vec[s:s + step].tolist(), documents=[r["send"] for r in rows[s:s + step]],
                       metadatas=[sch.metadata(r, s + j, key, run, meta_file, EMBED_MODEL) for j, r in enumerate(rows[s:s + step])])
    except Exception as e:
        try:
            col.delete(ids=ids)  # 반쯤 넣은 새 판을 걷음 — 못 걷어도 검색은 목록표의 판만 씀(live 거름) · 다음 sync 의 sweep
        finally:
            log(con, key, run, "실패", f"{type(e).__name__}: {e}")
        raise


def drop_run(col, con, key: str, run: str) -> None:
    try:
        col.delete(where={"run_id": run})
    except Exception as e:  # 못 지운 옛 판은 검색에서 걸러지고 다음 sync 의 청소에서 다시
        log(con, key, run, "옛 판 지우기 실패", f"{type(e).__name__}: {e}")


def remove(col, con, key: str, why: str) -> None:
    row = con.execute("SELECT run_id FROM docs WHERE doc_key=?", (key,)).fetchone()
    if row:
        drop_run(col, con, key, row[0])
        con.execute("DELETE FROM docs WHERE doc_key=?", (key,))
        con.commit()
        log(con, key, row[0], "지움", why)


def source_state(p: Path) -> str:
    """있음 · 없어짐(폴더는 읽히는데 파일이 없음) · 접근 불가(폴더가 없거나 못 읽음 — 외장 디스크 · 네트워크 · 권한 · 잠깐의 오류) — 접근 불가는 안 지움"""
    try:
        if p.exists():
            return "있음"
        return "접근 불가" if p.name in os.listdir(p.parent) else "없어짐"
    except OSError:
        return "접근 불가"


def gone_sources(out: Path, con) -> dict[str, str]:
    """jobs.sqlite 가 있으면: 같은 내용(sha256)으로 끝난 원본 파일이 모두 「없어짐」인 문서 {doc_key: 까닭} · 하나라도 접근 불가면 지우지 않고 이력만"""
    jobs = out / "jobs.sqlite"
    if not jobs.is_file():
        return {}
    j = sqlite3.connect(jobs)
    paths: dict[str, list[str]] = {}
    for sha, p in j.execute("SELECT sha256, path FROM jobs WHERE status='끝'"):
        paths.setdefault(sha, []).append(p)
    j.close()
    gone = {}
    for key, doc in con.execute("SELECT doc_key, doc_id FROM docs").fetchall():
        states = {source_state(Path(p)) for p in paths.get(doc, [])}
        if states == {"없어짐"}:
            gone[key] = f"원본 파일이 없어짐: {paths[doc][0]}"
        elif states and "있음" not in states:
            log(con, key, None, "원본 접근 불가 — 안 지움", paths[doc][0])
    return gone


def sync(out: Path, db: Path | None = None, embed=None) -> dict[str, int]:
    """결과 폴더 → 색인. 다시 돌려도 바뀐 것만 · 실패한 문서는 옛 판 그대로 두고 다음 문서로"""
    if not out.is_dir():
        raise SystemExit(t("store_unreadable", out=out))
    col, con = open_store(db or out / "chroma")
    found, count = docs_in(out), {}
    if not found and con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]:
        con.close()
        raise SystemExit(t("store_empty", out=out))
    for key, chunks in found.items():
        try:
            state = put(col, con, out, key, chunks, embed)
        except Exception as e:  # 한 문서가 막혀도 다음으로 — 까닭은 history
            state = "실패"
            print(f"⚠ {key}: {type(e).__name__}: {str(e)[:200]}")
        count[state] = count.get(state, 0) + 1
    gone = {k: "결과 폴더에서 청크 파일이 없어짐" for (k,) in con.execute("SELECT doc_key FROM docs") if k not in found} | gone_sources(out, con)
    for key, why in gone.items():
        remove(col, con, key, why)
    count["지움"] = len(gone)
    sweep(col, con)
    con.close()
    return count


def sweep(col, con) -> None:
    """목록표에 없는 판(실패 · 옛 판 지우기 실패로 남은 것)을 걷음"""
    live = list(live_runs(con))
    try:
        col.delete(where={"run_id": {"$nin": live}} if live else {"schema": sch.SCHEMA})
    except Exception as e:
        log(con, "*", None, "청소 실패", f"{type(e).__name__}: {e}")


def live_runs(con) -> dict[str, str]:
    return {run: key for key, run in con.execute("SELECT doc_key, run_id FROM docs")}


def query(col, con, qv, n: int, filters: dict | None = None) -> list[tuple[str, int, float]]:
    """우리 질문 벡터로만(query_embeddings) — (doc_key, 청크 번호, 코사인 점수) · 목록표에 살아 있는 판만"""
    total = col.count()
    if not total:
        return []
    got = col.query(query_embeddings=[np.asarray(qv, dtype=np.float32).tolist()], n_results=min(n, total), where=sch.where(filters),
                    include=["metadatas", "distances"])
    live = live_runs(con)
    return [(m["doc_key"], m["chunk_index"], round(1.0 - d, 4)) for m, d in zip(got["metadatas"][0], got["distances"][0]) if live.get(m["run_id"]) == m["doc_key"]]


def main() -> None:
    ap = argparse.ArgumentParser(description=t("store_desc"))
    ap.add_argument("action", choices=["sync", "remove", "stats"])
    ap.add_argument("target", nargs="?", help=t("store_target"))
    ap.add_argument("--db", type=Path, help=t("store_db"))
    a = ap.parse_args()
    if a.action == "sync":
        out = Path(a.target)
        import pipeline
        import embedder
        cache = {}
        print(sync(out, a.db, lambda: cache.setdefault("e", embedder.Embedder(pipeline.TOKENIZER))))
        return
    if a.db is None:
        raise SystemExit(t("need_db"))
    col, con = open_store(a.db)
    if a.action == "remove":
        remove(col, con, a.target, "사용자가 지움(store.py remove)")
    print({"chunks": col.count(), "docs": con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]})


if __name__ == "__main__":
    main()
