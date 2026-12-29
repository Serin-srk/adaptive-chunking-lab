"""폴더 통째 처리 — 폴더 아래 문서를 하나씩 파이프라인에 넣고, 작업 기록(SQLite)과 검색용 벡터를 남긴다.

실행: uv run python scripts/batch.py <폴더> [--ocr-lang iso:ko] [--method <모드>] [--policy-file <정책.json>] [--ai | --no-ai] [--scans claude|none] [--formulas claude|docling] [--pictures claude|none] [--out <폴더>]
      [--workers N] [--ai-workers M] [--embed <모델>] [--embed-batch B] [--redo-problems] [--chroma <Chroma 폴더>]
결과: <결과 폴더>/<원래 하위 폴더>/<문서>.chunks.jsonl · .meta.json · .vectors.npy(청크와 같은 순서) + <결과 폴더>/jobs.sqlite(작업 기록) · embed.json(벡터를 만든 모델)
- 임베딩 모델: 처음 고른 설정(settings.py · 기본 BGE-M3) · --embed <허깅페이스 이름 | 파일.py:함수 | none(청킹만 · 벡터 없음)>으로 이번만 바꿈 · search.py 는 embed.json 의 모델을 씀 ·
  모델이 바뀌면 이 폴더의 벡터를 모두 다시 만듦(청크는 그대로) · 다시 만들다 멈추면 search 가 멈춤 — 옛 · 새 모델 벡터가 섞이지 않게(2026-12-13)
- 다시 돌리면 이어서: 같은 내용(sha256) · 같은 방식으로 끝난 파일은 건너뛰고, 실패했거나 처리 중에 멈춘 파일만 다시
- 병렬(조각 P): --workers N 이면 변환 · 자르기만 프로세스 N 개(문서마다 결과 파일이 따로라 겹치지 않음) · 임베딩 · 기록은 이 프로세스 하나(BGE-M3 한 번만) ·
  기본 1 = 차례로(같은 결과 — tests/test_parallel.py) · AI 동시 수는 --ai-workers(프로세스마다 · 총 = N × M) · 진행률 [끝/전체] · jobs 의 stage(대기 · 변환 · 자르기 · 임베딩 · 끝 · 실패)
- 같은 내용 DOCX/PDF 짝(source_pick.py · 이름이 아니라 글 · 숫자 · 그림 · 서명): 하나만 처리 · 임베딩 — 건너뛴 쪽은 jobs 에 까닭 · 판단 전부는 <결과>/source_pick.json · 불확실하면 둘 다
- 메모리: 일꾼 프로세스마다 Docling 모델을 따로 올림 — N 은 코어 수를 넘지 않게 자름 · 임베딩 캐시는 문서마다 비움
- 문제 기록: 끝난 파일도 품질 점검표의 「실패」 항목 · Fallback 경고(AI 실패 · 방식 대체)를 jobs 의 problems 에 · `--redo-problems` 면 그 파일만 다시
  (AI 답은 캐시되므로 다시 돌려도 실패했던 칸 · 쪽 · 그림만 새로 부름 — ai.py)
- 한 파일이 실패해도 다음 파일로 — 까닭은 jobs.sqlite 의 error · 끝에 요약
- 유료 AI(스캔 · 수식 · 그림 · 생김새 투표)는 기본 끔(무료 · pipeline 과 같음) — --ai 면 모두 켬 · 단계마다 따로 줘도 됨
- 정형 CSV · 숫자 엑셀은 자르지 않음 — 표 목록 <문서>.table.json 만(tables.py · pandas) · 글 CSV(글 칸 30% 이상)는 청킹 — 문서 하나(pipeline.py)와 같은 규칙
계획: 내부 기록 · 새 패키지 없음(decisions 2026-11-27 「백엔드 다시 정함」)
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

import ai
import ai_breaker
import cache_trim
import pipeline
import policy
import search_title
import settings
import source_pick
import tables
from batch_plan import KINDS, SCHEMA, done_as, drop_gone, drop_moved, files, mark, open_db, out_dirs, own_folder, plan, result_file, settings_tag  # noqa: F401 — 작업 기록 · 다시 할지(나눈 파일 · 다시 내보냄)
from messages import t

OUT = pipeline.ROOT / "experiments" / "batch"
EMBED_FILE = "embed.json"


def problems_of(chunks: Path) -> str | None:
    """품질 점검표에서 다시 볼 것 — 「실패」 항목과 Fallback 경고(AI 실패 · 방식 대체 · 읽기 점검)"""
    q = chunks.with_name(chunks.name.replace(".chunks.jsonl", ".quality.json"))
    if not q.is_file():
        return None
    items = json.loads(q.read_text(encoding="utf-8"))["items"]
    bad = [k for k, v in items.items() if v["status"] == "실패" or (k == "Fallback" and v["status"] == "경고")]
    return " · ".join(bad) or None


def save_vectors(chunks: Path, embed, force: bool = False) -> Path:
    """청크마다 임베딩 벡터(정규화) — 이미 있고 수가 맞으면 다시 안 만듦(force = 모델이 바뀌어 다시)"""
    rows = [json.loads(x) for x in chunks.read_text(encoding="utf-8").splitlines() if x.strip()]
    path = chunks.with_name(chunks.name.replace(".chunks.jsonl", ".vectors.npy"))
    if not force and path.exists() and len(np.load(path)) == len(rows):
        return path
    title = search_title.saved(chunks)
    texts = search_title.texts(rows, title)  # PDF(논문 아님)면 「문서 제목 > 소제목 > 」을 앞에 — 청크 파일은 그대로(S8)
    limit = getattr(getattr(embed, "model", None), "max_seq_length", None)  # 고른 모델의 입력 한도 — 넘는 조각은 뒤가 잘린 채 임베딩됨
    if limit and (long := sum(r.get("tokens", 0) + (tables.count(x.removesuffix(r["embed"])) if title else 0) > limit for r, x in zip(rows, texts))):
        print(t("embed_too_long", n=long, limit=limit, name=chunks.name))
    np.save(path, np.asarray(embed(texts), dtype=np.float32) if rows else np.zeros((0, 0), dtype=np.float32))
    return path


def work(path: Path, out: Path, method: str, a, pair: dict | None = None) -> dict:
    """변환 · 자르기(일꾼 프로세스에서도 돎 — DB · 임베딩은 안 만짐). 실패는 값으로 돌려줌 ·
    pair = 같은 내용 원본 짝(고른 쪽) — DOCX 를 골랐으면 쪽 번호를 짝 PDF 에서 빌림(--pages-from 과 같음)"""
    start = time.perf_counter()
    try:
        if method == tables.METHOD:  # 표 카드도 임베딩(표 검색 · 2026-11-30) — 카드가 없으면(표 시트 없음) 벡터 없음
            info = tables.write(path, out)
            return {"info": info, "chunks": info.get("cards"), "sec": time.perf_counter() - start}
        pages = Path(pair["pdf"]) if pair and pair["keep"] == "docx" else None
        chunks = pipeline.run(path, a.ocr_lang, a.method, out, a.formulas, a.pictures, pages, a.scans, pair, getattr(a, "repair", "rules"), getattr(a, "figures", "record"),
                              user_policy=policy.load(getattr(a, "policy_file", None)), how_classify=getattr(a, "classify", "rules"), ai_mode=getattr(a, "ai_mode", None))
        info = json.loads(chunks.with_name(chunks.name.replace(".chunks.jsonl", ".meta.json")).read_text(encoding="utf-8"))
        return {"info": info, "chunks": str(chunks), "sec": time.perf_counter() - start}
    except (Exception, SystemExit) as e:  # 한 파일이 막혀도 다음으로 — 까닭은 기록(KeyboardInterrupt 는 「처리 중」으로 남겨 다음에 이어서)
        return {"error": f"{type(e).__name__}: {e}"[:500], "sec": time.perf_counter() - start}


def finish(con, path: Path, got: dict, embed) -> str:
    """임베딩(이 프로세스 · 한 번 읽은 BGE-M3) · 기록 — 끝 · 실패"""
    if "error" not in got and got["chunks"] and embed:  # embed None = 임베딩 안 씀(설정 none)
        mark(con, path, stage="임베딩")
        try:
            save_vectors(Path(got["chunks"]), embed())
            if side := (got["info"].get("table_cards") or {}).get("file"):  # 작은 엑셀 옆 표 카드(C9)도 임베딩
                save_vectors(Path(got["chunks"]).with_name(side), embed())
        except Exception as e:  # 임베딩만 실패해도 그 파일만 실패로
            got = {"error": f"임베딩 {type(e).__name__}: {e}"[:500], "sec": got["sec"]}
    if "error" in got:
        mark(con, path, status="실패", stage="실패", error=got["error"], sec=round(got["sec"], 1))
        return "실패"
    problems = problems_of(Path(got["chunks"])) if got["chunks"] else None
    waiting = any(u.get("waiting") for u in (got["info"].get("ai_usage") or {}).values())  # app 모드 — AI 앱 답을 기다림: 다시 돌리면 그 답을 넣으려고 「끝」으로 안 적음
    mark(con, path, status="AI 대기" if waiting else "끝", stage="끝", used=got["info"]["method"], chunks=got["info"]["chunks"], sec=round(got["sec"], 1), problems=problems)
    return "끝"


def embed_model(out: Path) -> str:
    """결과 폴더의 벡터를 만든 모델 — 기록이 없으면 BGE-M3(옛 결과) · 다시 만들다 멈췄으면 멈춤(search 가 부름)"""
    f = out / EMBED_FILE
    got = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"model": pipeline.TOKENIZER}
    if got.get("pending"):
        raise SystemExit(t("embed_unfinished", model=got["model"], out=out))
    if got["model"] == "none":
        raise SystemExit(t("embed_none", out=out))
    if ":" in got["model"] and got["model"] != settings.load().get("embed"):  # 「파일.py:함수」는 사용자 코드 — 결과 폴더(남이 준 것일 수도)가 아니라 이 컴퓨터 설정에 적힌 것만 실행
        raise SystemExit(t("embed_fn_not_mine", fn=got["model"], out=out))
    return got["model"]


def switch_model(out: Path, model: str, embed) -> None:
    """모델이 바뀌면(또는 바꾸다 멈췄으면) 폴더의 청크 벡터를 모두 새 모델로 — 그동안은 pending 이라 search 가 안 씀 · none 으로 만든 청크도 여기서 처음 벡터가 생김"""
    f = out / EMBED_FILE
    old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"model": pipeline.TOKENIZER}
    if model == "none":
        f.write_text(json.dumps({"model": model}), encoding="utf-8")  # 벡터는 그대로 두되 search 가 안 씀(새 문서엔 벡터가 없음)
        return
    chunk_files = sorted(out.rglob("*.chunks.jsonl"))
    if chunk_files and (old.get("pending") or old["model"] != model):
        e = embed()  # 모델부터 열어 봄 — 이름이 틀렸거나 못 받으면 아무것도 안 바꾸고 멈춤
        f.write_text(json.dumps({"model": model, "pending": True}), encoding="utf-8")
        print(t("re_embed", old=old["model"], new=model, n=len(chunk_files)))
        for chunks in chunk_files:
            save_vectors(chunks, e, force=True)
    f.write_text(json.dumps({"model": model}), encoding="utf-8")


def go(con, jobs: list, outs: dict, a, picks: dict, workers: int, report) -> None:
    """변환 · 자르기 — 일꾼 1 이면 차례로(같은 프로세스) · 2 이상이면 프로세스 N 개(임베딩 · 기록은 report 가 이 프로세스에서)"""
    if workers == 1:
        for path, (_, method) in jobs:
            mark(con, path, stage="변환 · 자르기")
            report(path, work(path, outs[path], method, a, picks["use"].get(path)))
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        with ProcessPoolExecutor(workers) as ex:
            futures = {ex.submit(work, path, outs[path], method, a, picks["use"].get(path)): path for path, (_, method) in jobs}
            for path in futures.values():
                mark(con, path, stage="변환 · 자르기")
            for f in as_completed(futures):
                try:
                    got = f.result()
                except Exception as e:  # 일꾼 프로세스가 죽음(메모리 부족 등 · BrokenProcessPool) — 그 파일은 실패로 적고 끝까지 · 다시 돌리면 실패한 것만(2026-11-30 S2)
                    got = {"error": f"일꾼 프로세스 {type(e).__name__}: {e}"[:500], "sec": 0.0}
                report(futures[f], got)


def run(folder: Path, a, embed=None) -> dict[str, int]:
    """폴더 전체 — workers 1 이면 지금처럼 차례로(같은 프로세스), 2 이상이면 변환 · 자르기만 프로세스 N 개 · 임베딩 · 기록은 여기 하나"""
    con, cache, workers = open_db(a.out), {}, max(1, getattr(a, "workers", 1))

    model = getattr(a, "embed", None) or pipeline.TOKENIZER

    def lazy():
        if "e" not in cache:
            import embedder
            cache["e"] = embed or embedder.Embedder(model, getattr(a, "embed_batch", 16))
        return cache["e"]
    own_folder(a.out, folder)
    if model not in ("none", pipeline.TOKENIZER):
        lazy()  # 고른 모델 · 함수부터 열어 봄 — 이름이 틀렸으면 문서를 변환하기 전에 멈춤(기본 BGE-M3 는 쓸 때 엶)
    every = files(folder, a.out)
    drop_gone(con, folder, a.out, every)  # 새 모델로 다시 임베딩하기 전에(R4 #14)
    switch_model(a.out, model, lazy)
    seen: dict = {}  # 이번 실행에서 맡은 내용 — 같은 내용 파일은 하나만(차례로 할 때와 같게)
    picks = source_pick.pick(every) if getattr(a, "pick_sources", True) else {"pairs": [], "skip": {}, "use": {}, "unread": {}}
    (a.out / "source_pick.json").write_text(json.dumps({"pairs": picks["pairs"], "unread": picks["unread"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    outs = out_dirs(folder, every, a.out, picks["skip"])
    for p in every:
        drop_moved(p, folder, a.out, outs[p])
    jobs = [(p, j) for p in every if (j := plan(con, p, a, seen, picks["skip"], outs[p]))]
    count = {"끝": 0, "건너뜀": len(every) - len(jobs), "실패": 0}
    done = 0

    def report(path, got):
        nonlocal done
        state = finish(con, path, got, None if model == "none" else lazy)
        count[state] += 1
        if ai_breaker.without_ai((got.get("info") or {}).get("ai_usage")):
            count["AI 없이"] = count.get("AI 없이", 0) + 1  # 그런 파일이 있을 때만 생김
        done += 1
        if hasattr(cache.get("e"), "cache"):
            cache["e"].cache.clear()  # 문서마다 비움 — 폴더가 커도 메모리가 늘지 않게(같은 문서 안 중복만 아낌)
        print(t("progress", done=done, total=len(jobs), state=t(state), path=path.relative_to(folder), sec=got["sec"]), flush=True)
    go(con, jobs, outs, a, picks, workers, report)
    con.close()
    return count


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=t("d_batch"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--ocr-lang", action="append", help=t("ocr_lang"))
    ap.add_argument("--method", help=t("method", default=pipeline.DEFAULT_METHOD, fallback=pipeline.FALLBACK_METHOD))
    ap.add_argument("--policy-file", type=Path, help=t("policy_file"))
    ap.add_argument("--ai", action=argparse.BooleanOptionalAction, help=t("ai"))
    ap.add_argument("--scans", choices=["claude", "none"], help=t("scans"))
    ap.add_argument("--formulas", choices=["claude", "docling"], help=t("formulas"))
    ap.add_argument("--pictures", choices=["claude", "none"], help=t("pictures"))
    ap.add_argument("--classify", choices=["vote", "rules"], help=t("classify"))
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--workers", type=int, default=1, help=t("workers"))
    ap.add_argument("--ai-workers", type=int, help=t("ai_workers"))
    ap.add_argument("--embed", help=t("embed"))
    ap.add_argument("--embed-batch", type=int, default=16, help=t("embed_batch"))
    ap.add_argument("--chroma", type=Path, help=t("b_chroma"))
    ap.add_argument("--repair", choices=["none", "rules", "rules+ocr", "rules+ocr+ai"], default="rules", help=t("repair"))
    ap.add_argument("--figures", choices=["record", "typed", "none"], default="record", help=t("figures"))
    ap.add_argument("--no-pick-sources", dest="pick_sources", action="store_false", help=t("no_pick"))
    ap.add_argument("--redo-problems", action="store_true", help=t("redo"))
    return ap


def main() -> None:
    a = parser().parse_args()
    ai.choose(a)
    ai.scope_tasks(a.folder)
    a.embed = a.embed or settings.load().get("embed")  # 이번만(--embed) > 처음 고른 설정 > BGE-M3
    policy.load(a.policy_file, a.method)  # 고를 수 있는 방식인지 · 정책 파일 모양 — 파일을 처리하기 전에(옛 실험 방식은 막음)
    if a.chroma and (a.embed or pipeline.TOKENIZER) != pipeline.TOKENIZER:
        raise SystemExit(t("chroma_bge_batch"))
    cache_trim.trim_all()
    if not a.folder.is_dir():
        raise SystemExit(t("no_folder", path=a.folder))
    if a.ai_workers:
        os.environ["CHUNKING_LAB_AI_WORKERS"] = str(a.ai_workers)  # 일꾼 프로세스가 물려받음
        ai.WORKERS = a.ai_workers
    a.workers = max(1, min(a.workers, os.cpu_count() or 1))  # 코어 수를 넘지 않게
    count = run(a.folder, a)
    if ai.app_on() and (n := ai.app_pending()):
        print(t("app_todo", n=n, dir=ai.tasks_dir()))
    print(t("batch_done", done=count["끝"], skipped=count["건너뜀"], failed=count["실패"], log=a.out / "jobs.sqlite"))
    if count.get("AI 없이"):
        print(t("batch_without_ai", n=count["AI 없이"]))
    if a.chroma:
        import store
        print(f"— Chroma {store.sync(a.out, a.chroma)} · {a.chroma}")  # 벡터는 방금 만든 npy 그대로(임베딩 다시 안 함)
    if count["실패"]:
        sys.exit(1)  # 부른 프로그램 · 셸도 실패를 알게


if __name__ == "__main__":
    main()
