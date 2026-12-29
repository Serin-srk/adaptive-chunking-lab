"""폴더 처리의 작업 기록 · 무엇을 다시 할지(batch.py 에서 나눔 · 2026-12-13 공개 전 검수 — 파일 300줄)
작업 기록 jobs.sqlite · 다룰 파일 · 결과 자리 · 결과 폴더 하나 = 입력 폴더 하나 · 끝난 문서를 다시 할지(내용 · 방식 · 설정 지문 · 결과 파일 · AI 대기)."""
import hashlib
import json
import os
import shutil
import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path

import policy
import search_title
import tables
from messages import t

KINDS = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".md", ".csv", ".txt", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
SCHEMA = ("CREATE TABLE IF NOT EXISTS jobs (path TEXT PRIMARY KEY, sha256 TEXT, status TEXT, method TEXT, used TEXT, "
          "chunks INTEGER, error TEXT, sec REAL, updated TEXT, problems TEXT, stage TEXT)")


def files(folder: Path, skip: Path | None = None) -> list[Path]:
    """다룰 문서 — 숨김 파일 · 숨김 폴더 안 · 워드 잠금 파일(~$…) · 결과 폴더(skip · 입력 폴더 안에 둔 경우) 안은 뺌"""
    skip = skip.resolve() if skip else None
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in KINDS and not p.name.startswith("~$")
                  and not any(x.startswith(".") for x in p.relative_to(folder).parts) and not (skip and p.resolve().is_relative_to(skip)))



def open_db(out: Path) -> sqlite3.Connection:
    out.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(out / "jobs.sqlite")
    con.execute(SCHEMA)
    have = [c[1] for c in con.execute("PRAGMA table_info(jobs)")]
    for col in ("problems", "stage"):  # 옛 기록(2026-11-28 전)에 칸을 더함
        if col not in have:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
    return con



def mark(con: sqlite3.Connection, path: Path, **cols) -> None:
    cols |= {"path": str(path), "updated": datetime.now().isoformat(timespec="seconds")}
    names = ", ".join(cols)
    con.execute(f"INSERT INTO jobs ({names}) VALUES ({', '.join('?' * len(cols))}) "
                f"ON CONFLICT(path) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in cols if k != 'path')}", list(cols.values()))
    con.commit()



def done_as(con: sqlite3.Connection, digest: str, method: str, redo_problems: bool = False) -> str | None:
    """같은 내용 · 같은 방식으로 이미 끝난 파일의 경로(없으면 None) · redo_problems 면 문제가 남은 것은 안 끝난 것으로"""
    clean = " AND (problems IS NULL OR problems = '')" if redo_problems else ""
    row = con.execute(f"SELECT path FROM jobs WHERE sha256=? AND method=? AND status='끝'{clean}", (digest, method)).fetchone()
    return row[0] if row else None



def settings_tag(a) -> str:
    """결과를 바꾸는 설정(AI 방식 · 모델 주소 · 단계 선택 · OCR 언어 · 복구 · 그림 · 정책 파일)의 짧은 지문 — 바뀌면 끝난 문서도 다시"""
    pol = getattr(a, "policy_file", None)
    got = [(getattr(a, "ai_mode", None) or {}).get("ai"), os.environ.get("CHUNKING_LAB_AI_URL"), os.environ.get("CHUNKING_LAB_AI_MODEL"),
           *(getattr(a, k, None) for k in ("scans", "formulas", "pictures", "classify", "ocr_lang", "repair", "figures")),
           hashlib.sha256(pol.read_bytes()).hexdigest() if pol and pol.is_file() else None]
    return hashlib.sha256(json.dumps(got, default=str).encode()).hexdigest()[:8]



def result_file(path: Path, out: Path) -> Path:
    """그 문서가 끝나면 생기는 파일(표 목록 길은 .table.json · 아니면 meta) — 지워졌으면 다시"""
    stem = unicodedata.normalize("NFC", path.stem)
    return out / (f"{stem}.table.json" if tables.is_table(path) else f"{stem}.meta.json")



def went_without_ai(meta: Path) -> bool:
    """저장된 meta 의 AI 사용량에 실패 · 건너뜀 · 키 없음이 남았나(ai_breaker.without_ai) — 표 목록 길 · 못 읽는 파일은 아님"""
    import ai_breaker
    try:
        usage = json.loads(meta.read_text(encoding="utf-8")).get("ai_usage")
    except (OSError, ValueError):
        return False
    return bool(ai_breaker.without_ai(usage))


def plan(con, path: Path, a, seen: dict, twins: dict, out: Path) -> tuple[str, str] | None:
    """(sha256, 방식) — 이미 끝났거나 · 이번 실행에서 같은 내용을 이미 맡았거나 · 같은 내용 DOCX/PDF 짝의 다른 쪽이면 None(건너뜀으로 기록)"""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    titled = "+제목" if path.suffix.lower() == ".pdf" and a.method in (None, search_title.METHOD) else ""  # 제목 붙이기(S8) 전에 끝난 PDF 는 다시
    method = tables.METHOD if tables.is_table(path) else f"{a.method or f'auto:{policy.VERSION}'}#{settings_tag(a)}{titled}"  # 자동은 정책 판으로 기록(판이 바뀌면 다시)
    if path in twins:  # 원본은 그대로 · 처리 · 임베딩만 하나(source_pick.py)
        pair = twins[path]
        other = pair["docx"] if pair["keep"] == "docx" else pair["pdf"]
        mark(con, path, sha256=digest, status="건너뜀", stage="끝", method=method, error=f"같은 내용 원본 짝 — {other} 를 처리 · {' / '.join(pair['why'])}"[:500])
        return None
    prev = seen.get((digest, method)) or done_as(con, digest, method, getattr(a, "redo_problems", False))
    if prev == str(path) and not result_file(path, out).exists():  # 끝났다고 적혔지만 결과 파일이 없음 — 다시
        prev = None
    if prev == str(path) and getattr(a, "redo_problems", False) and went_without_ai(result_file(path, out)):
        prev = None  # 문제 기록이 생기기 전(R3 전) 결과라도 meta 의 사용량에 AI 없이 처리한 곳이 있으면 다시(R4 #11)
    if prev:
        if prev != str(path):
            mark(con, path, sha256=digest, status="건너뜀", method=method, error=f"같은 내용이 이미 끝남: {prev}")
        return None
    mark(con, path, sha256=digest, status="처리 중", stage="대기", method=method, error=None)
    seen[(digest, method)] = str(path)
    return digest, method



def out_dirs(folder: Path, every: list[Path], out: Path, skip=()) -> dict[Path, Path]:
    """문서마다 결과 자리(입력 폴더 모양 그대로) — 같은 자리에 이름이 같은 문서(보고서.pdf · 보고서.docx)가 둘 이상 처리되면 각각 <이름+확장자> 폴더로(덮어쓰지 않게)
    · 같은 내용 짝이라 건너뛰는 문서(skip)는 세지 않음 — 짝 중 처리하는 쪽은 원래 자리 그대로 · 건너뛰는 쪽은 <이름+확장자>(결과를 안 씀)"""
    place = {p: out / p.parent.relative_to(folder) for p in every}
    stem = {p: unicodedata.normalize("NFC", p.stem) for p in every}
    names = [(place[p], stem[p]) for p in every if p not in skip]
    names += [(place[p], f"{stem[p]}.tables") for p in every if p not in skip and p.suffix.lower() == ".xlsx"]  # 작은 엑셀 옆 카드 이름도 자리를 차지(R4 #4)
    clash = lambda p: names.count((place[p], stem[p])) > 1 or p.suffix.lower() == ".xlsx" and names.count((place[p], f"{stem[p]}.tables")) > 1  # noqa: E731
    return {p: place[p] / p.name if p in skip or clash(p) else place[p] for p in every}



TAILS = ("chunks.jsonl", "meta.json", "vectors.npy", "changes.jsonl", "units.jsonl", "blocks.jsonl", "docling.json", "source.txt",
         "quality.json", "figures.json", "table.json", "ai_check.json")  # pipeline · tables · figures · quality · ai_check 가 문서마다 쓰는 파일


def drop_moved(path: Path, folder: Path, out: Path, new: Path) -> None:
    """같은 이름 문서가 생기거나 없어져 자리가 바뀐 문서 — 옛 자리(<자리> · <자리>/<파일 이름>)에 남은 이 문서 결과(meta 의 source 가 이 문서)를 지움(검색에 두 번 나오지 않게)"""
    place, stem = out / path.parent.relative_to(folder), unicodedata.normalize("NFC", path.stem)
    for old in {place, place / path.name} - {new}:
        meta = old / f"{stem}.meta.json"
        if not (meta.is_file() and json.loads(meta.read_text(encoding="utf-8")).get("source") == unicodedata.normalize("NFC", str(path))):
            continue
        for name in (stem, f"{stem}.tables"):
            for tail in TAILS:
                (old / f"{name}.{tail}").unlink(missing_ok=True)
        shutil.rmtree(old / f"{stem}.figures", ignore_errors=True)
        if old != place and not any(old.iterdir()):
            old.rmdir()  # 비어 버린 <파일 이름> 폴더


def drop_gone(con, folder: Path, out: Path, every: list[Path]) -> int:
    """입력 폴더에서 사라진 문서의 결과(meta 의 source 가 이 폴더 안인데 없음)를 지움 — 검색 · 새 임베딩에 안 섞이게(R4 #14)
    · jobs 는 「원본 없음」으로(같은 내용을 새 이름으로 옮겼으면 새 이름이 다시 처리됨)"""
    here, root = {unicodedata.normalize("NFC", str(p)) for p in every}, unicodedata.normalize("NFC", str(folder.resolve()))
    gone = 0
    for meta in sorted(out.rglob("*.meta.json")):
        try:
            src = json.loads(meta.read_text(encoding="utf-8")).get("source") or ""
        except (OSError, ValueError):
            continue
        if not src.startswith(root + os.sep) or src in here or Path(src).exists():
            continue
        stem = meta.name[:-len(".meta.json")]
        for name in (stem, f"{stem}.tables"):
            for tail in TAILS:
                (meta.parent / f"{name}.{tail}").unlink(missing_ok=True)
        shutil.rmtree(meta.parent / f"{stem}.figures", ignore_errors=True)
        mark(con, Path(src), status="원본 없음", stage="끝")
        gone += 1
    if gone:
        print(t("gone_results", n=gone))
    return gone


def own_folder(out: Path, folder: Path) -> None:
    """결과 폴더 하나 = 입력 폴더 하나 — 다른 폴더 결과와 섞여 검색 · 임베딩되지 않게 처음 입력 폴더를 적어 두고 다르면 멈춤"""
    f, me = out / "input.json", str(folder.resolve())
    got = json.loads(f.read_text(encoding="utf-8"))["folder"] if f.is_file() else None
    if got and got != me:
        raise SystemExit(t("other_folder", out=out, got=got))
    out.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"folder": me}, ensure_ascii=False), encoding="utf-8")
