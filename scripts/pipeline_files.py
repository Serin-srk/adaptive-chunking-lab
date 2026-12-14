"""문서 하나의 결과 파일 쓰기 — 청크 · meta · 바꾼 내용 · 단위 · 블록 · 변환한 문서(pipeline.py 에서 나눔 · 2026-12-13 공개 전 검수 — 파일 300줄)"""
import importlib.metadata as meta
import json
import unicodedata
from datetime import datetime
from pathlib import Path

from huggingface_hub import snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError

import quality
from messages import read_word, t
import strategies as strat
from chunk_records import doc_fields

TOKENIZER = strat.SEMANTIC_MODEL  # = pipeline.TOKENIZER

def revision(model: str) -> str | None:
    """임베딩 모델의 내려받은 판(스냅숏 해시) — 캐시에 없으면 None(모름)"""
    try:
        return Path(snapshot_download(model, local_files_only=True)).name
    except LocalEntryNotFoundError:
        return None



def not_other(path: Path, out: Path) -> None:
    """같은 결과 폴더에 이름이 같은 다른 원본의 결과가 있으면 멈춤(문서 하나씩 돌릴 때 덮어쓰지 않게 · 같은 원본을 다시 돌리는 것은 됨)"""
    meta = out / f"{unicodedata.normalize('NFC', path.stem)}.meta.json"
    got = json.loads(meta.read_text(encoding="utf-8")).get("source") if meta.is_file() else None
    if got and Path(got).resolve() != path.resolve():
        raise SystemExit(t("same_name_other", out=out, got=got))


def write(path: Path, out: Path, rows: list[dict], info: dict, changes: list[dict] | None = None, doc=None, units: list[dict] | None = None,
          blocks: list[dict] | None = None) -> Path:
    """청크 · meta · (AI 가 글을 바꿨으면) 바꾼 내용 <이름>.changes.jsonl — 칸마다 단계 · 쪽 · 요소 · 전 · 후
    · 변환한 문서 <이름>.docling.json(청크의 refs · at 을 원본 요소 · 글로 되짚는 재료 · 그림은 자리만)"""
    stem = unicodedata.normalize("NFC", path.stem)
    out.mkdir(parents=True, exist_ok=True)
    for old in (out / f"{stem}.meta.json", out / f"{stem}.vectors.npy"):  # meta = 「다 씀」 표시(맨 끝에 씀 · 도중에 끊기면 없음) · 벡터는 옛 청크 것(2026-11-30 S1)
        old.unlink(missing_ok=True)
    log = out / f"{stem}.changes.jsonl"
    log.unlink(missing_ok=True)  # 다시 돌릴 때 옛 기록이 남지 않게
    if changes:
        log.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in changes), encoding="utf-8")
    chunks = out / f"{stem}.chunks.jsonl"
    chunks.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    for name, recs, where, key in (("units", units, "expand", "units"), ("blocks", blocks, "content", "file")):
        f = out / f"{stem}.{name}.jsonl"
        f.unlink(missing_ok=True)  # 다른 방식으로 다시 돌릴 때 옛 파일이 남지 않게
        if recs is not None:  # units = 구조 단위(검색이 넘길 글을 조립할 때 읽음) · blocks = 블록마다 고른 규칙 · 크기 · 출처(A5)
            f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
            info[where] = info[where] | {key: f.name}
    saved, body = out / f"{stem}.docling.json", out / f"{stem}.source.txt"
    for old in (saved, body):
        old.unlink(missing_ok=True)  # 글만 뽑은 판(Fallback ②)에 옛 문서가 남지 않게
    if doc is not None:  # 청크의 at 이 가리키는 본문 글 그대로 — 저장한 문서를 다시 읽으면 OCR 표의 겹친 칸이 다르게 적힐 수 있음(내부 기록)
        body.write_text(strat.source_text(doc)[0], encoding="utf-8")
    if doc is not None:  # 그림 · 쪽 그림은 빼고(12쪽 PDF 3.3MB → 0.1MB) — 되짚기는 요소 · 글 · 상자만 씀
        d = doc.export_to_dict()
        for part in [*d.get("pages", {}).values(), *d.get("pictures", [])]:
            part.pop("image", None)
        saved.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    base = {"source": unicodedata.normalize("NFC", str(path)), "doc_id": rows[0]["doc_id"] if rows else doc_fields(path, "")["doc_id"],
            "created": datetime.now().isoformat(timespec="seconds"), "tokenizer": TOKENIZER,
            "tokenizer_revision": revision(TOKENIZER), "docling": meta.version("docling"), "chunks": len(rows),
            "docling_json": saved.name if doc is not None else None, "source_text": body.name if doc is not None else None}
    (out / f"{stem}.meta.json").write_text(json.dumps(base | info, ensure_ascii=False, indent=1), encoding="utf-8")
    for w in info.get("read_check", []):
        print(t("read_warn", w=read_word(w)))
    print(quality.line(quality.check(out, stem)))  # 품질 점검표 <이름>.quality.json(내부 기록)
    return chunks
