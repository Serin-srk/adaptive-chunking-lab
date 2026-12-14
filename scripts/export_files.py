"""결과 화면 파일 쓰기 — 쪽 그림 · 문서마다 화면 폴더(export_result.py 에서 나눔 · 2026-12-13 공개 전 검수 — 파일 300줄)"""
import hashlib
import json
import shutil
from pathlib import Path

from messages import t

PAGE_PX = 1000  # 쪽 그림 폭(실험 화면과 같은 급)
IMAGE_SUFFIXES = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def read_lines(f: Path) -> list[dict]:
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []



def pages(doc, source: Path, out: Path) -> list[dict]:
    """쪽 그림 — PDF 는 원본에서 다시 그림(docling.json 엔 그림이 없음) · 그림 파일은 그 쪽 프레임 · 그 밖은 None(글 보기)"""
    rows = [{"no": no, "image": None, "w": p.size.width, "h": p.size.height} for no, p in sorted(doc.pages.items())]
    suffix = source.suffix.lower()
    if not rows or not source.exists() or (suffix != ".pdf" and suffix not in IMAGE_SUFFIXES):
        return rows
    (out / "pages").mkdir(parents=True, exist_ok=True)
    if suffix == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(source)
        try:
            for r in rows:
                page = pdf[r["no"] - 1]
                page.render(scale=PAGE_PX / page.get_width()).to_pil().save(out / f"pages/{r['no']}.png")
                r["image"] = f"pages/{r['no']}.png"
        finally:
            pdf.close()
        return rows
    from PIL import Image
    with Image.open(source) as img:
        for r in rows:
            img.seek(r["no"] - 1)
            frame = img.convert("RGB")
            frame.thumbnail((PAGE_PX, PAGE_PX * 4))
            frame.save(out / f"pages/{r['no']}.png")
            r["image"] = f"pages/{r['no']}.png"
    return rows



def place(out_root: Path, stem: str, source: str) -> Path:
    """한 문서의 화면 폴더(빈 채로) — 이름이 같아도 원본이 다르면 <이름>-<원본 지문> · 다시 내보낼 때 지우는 것은 내보내기가 만든 폴더(run.json 있음)만"""
    name = stem if stem.strip(". ") else "doc"  # 「.」 「..」 같은 이름이 결과 폴더 자체를 가리키지 않게
    out = out_root / name
    run = out / "run.json"
    if (out.exists() and not run.is_file()) or (run.is_file() and json.loads(run.read_text(encoding="utf-8"))["meta"]["source"] != source):
        out = out_root / f"{name}-{hashlib.sha256(source.encode()).hexdigest()[:8]}"
    if out.exists():
        if not (out / "run.json").is_file():
            raise SystemExit(t("export_not_mine", out=out))
        shutil.rmtree(out)  # 다시 내보내면 옛 쪽 그림이 안 남게
    out.mkdir(parents=True)
    return out
