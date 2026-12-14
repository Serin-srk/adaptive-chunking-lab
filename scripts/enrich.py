"""Docling 변환 · 정리 뒤 약한 곳만 AI 로 보강 — 파이프라인(pipeline.py)과 실험 내보내기(export_run.py)가 함께 쓴다.

- 스캔 쪽: PDF 에서 글자층 없는 쪽 · 그림 파일(png · jpg · tif · 2026-12-11)의 글 칸을 AI 가 쪽 그림에서 다시 읽어 고침(scan_read · T10~T12)
- 수식: PDF 에 수식이 있으면 AI 가 쪽 그림에서 다시 읽음(formula_read · T32)
- 그림: 그림마다 AI 가 설명 · 누운 그림은 세움(picture_read · T34~T39)
  어느 회사 · 모델인지는 ai.ROLES 한 곳(지금 모두 Claude Haiku 5.5 — 스캔 · 그림 high, 수식 medium)
- 설명이 없는 그림은 그림 속 글(Docling · 무료)로 채움(picture_read.fill_inner_text)
키가 없거나 how 가 claude 가 아니면 그 단계는 건너뛰고 이유를 돌려준다(meta 에 남김). 요소 번호는 바뀌지 않는다.
"""
import tempfile
from pathlib import Path

import cleaner
import convert_docling
from messages import t
import formula_read
import picture_read
import scan_read


def has_key(what: str, role: str) -> str | None:
    """그 자리(ai.ROLES) 회사의 키를 읽는다. 없으면 멈추지 않고 None(그 단계는 건너뜀 — 이유는 meta 에)"""
    import ai
    try:
        return ai.key_for(role)
    except SystemExit as e:
        print(f"{what} — {e}")
        ai.no_key(role)
        return None


def no_key(role: str) -> str:
    import ai
    return f"{ai.ROLES[role]['회사'].title()} 키 없음"


def scans(doc, path: Path, how: str) -> dict:
    """스캔 쪽 글 고치기 — PDF · 그림 파일 · how == "claude" 일 때만. 스캔 쪽이 없으면 부르지 않음 · 키가 없으면 OCR 글 그대로"""
    image_file = path.suffix.lower() in convert_docling.IMAGE_SUFFIXES
    if how != "claude" or (path.suffix.lower() != ".pdf" and not image_file):
        return {"읽기": "안 함"}
    if not has_key(t("skip_scan"), "스캔"):
        return {"읽기": f"안 함({no_key('스캔')})"}
    if not image_file:
        return scan_read.read_scans(doc, path)
    with tempfile.TemporaryDirectory(prefix="chunking-lab-scan-") as tmp:  # 그림 파일은 원본 그림(세우고 · 작으면 키움)을 글자층 없는 PDF 로 감싸 같은 길로
        pages = file_pages(doc, path)
        if not pages:
            return {"읽기": "안 함(쪽 그림 없음)"}
        pdf = Path(tmp) / "pages.pdf"
        pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=scan_read.DPI)  # 그림 한 칸 = 그려 보낼 때 한 칸
        return scan_read.read_scans(doc, pdf) | {"세울 쪽": {}}  # 세운 사본을 만들 원본 PDF 가 없음 — 방향은 변환 때 이미 세움(P26)


def file_pages(doc, path: Path) -> list:
    """그림 파일의 쪽마다 원본 그림(세운 것 · 작으면 키움 scan_read.fill). Docling 쪽 그림은 그림 파일 dpi 만큼 작아짐
    (150dpi 595 × 841 → AI 에 286 × 404 · 300dpi 2294 × 3000 → 550 × 720 — 2026-12-11) · 세운 각도(P26)는 Docling 쪽 그림과 가장 닮은 쪽.
    쪽 그림이 없거나 쪽 수가 다르면 []"""
    from PIL import Image, ImageChops, ImageSequence, ImageStat
    frames = [picture_read.on_white(f) for f in ImageSequence.Iterator(Image.open(path))]
    if len(frames) != len(doc.pages) or not all(doc.pages[n].image for n in doc.pages):
        return []
    out = []
    for frame, n in zip(frames, sorted(doc.pages)):
        page = doc.pages[n].image.pil_image.convert("L")
        turns = [frame.rotate(-t, expand=True) for t in (0, 90, 180, 270)]
        out.append(min(turns, key=lambda im: ImageStat.Stat(ImageChops.difference(im.convert("L").resize(page.size), page)).sum[0]))
    return [scan_read.fill(im) for im in out]


def formulas(doc, path: Path, how: str) -> dict:
    """수식 다시 읽기 — PDF · 수식 있음 · how == "claude" 일 때만. 키가 없으면 Docling 글로 간다"""
    if how != "claude" or path.suffix.lower() != ".pdf" or not any(t.label == "formula" for t in doc.texts):
        return {"읽기": "안 함"}
    key = has_key(t("skip_formula"), "수식")
    return formula_read.read_formulas(doc, path, key) if key else {"읽기": f"안 함({no_key('수식')})"}


def pictures(doc, path: Path, how: str, ocr_lang: list[str] | None, only: set[str] | None = None) -> dict:
    """그림 설명 + 세우기(그림이 있고 how 가 claude · claude-selective 일 때만) 뒤, 설명이 없는 그림은 그림 속 글로 채움.
    only = 설명할 그림 ref(claude-selective · 그림 종류로 고름 — figures.needs_vlm) · None 이면 모두"""
    if how not in ("claude", "claude-selective") or not doc.pictures:
        out = {"설명": "안 함"}
    elif not has_key(t("skip_picture"), "그림"):
        out = {"설명": f"안 함({no_key('그림')})"}
    else:
        out = picture_read.read_pictures(doc, path, (ocr_lang or [None])[0], only)
    return out | {"그림 속 글로 채움": picture_read.fill_inner_text(doc)}


def ai_used(formulas_done: dict, pictures_done: dict, scans_done: dict | None = None) -> dict:
    """실제로 부른 유료 모델 — run.json meta["ai"](화면 문서 카드의 이름표 · board.models_used)"""
    return ({"스캔 쪽 읽기": scans_done["모델"]} if (scans_done or {}).get("읽은 쪽") else {}) | \
           ({"수식 읽기": formulas_done["모델"]} if "모델" in formulas_done else {}) | \
           ({"그림 설명": pictures_done["모델"]} if pictures_done.get("설명함") else {})


def convert_upright(path: Path, ocr_lang: list[str], convert, how_scans: str = "claude") -> tuple:
    """변환 → 정리 → 스캔 쪽 읽기. 스캔 읽기가 누운 쪽을 찾으면 그 쪽만 세운 PDF 사본으로 한 번 더 변환 · 정리 · 읽기
    (내부 기록 2026-11-26 「돌아간 쪽은 스캔 쪽 읽기와 함께 세운다」). 돌려줌: (doc, 읽은 파일, 정리, 스캔, 변환 초, opts).
    읽은 파일이 사본이면 시스템 임시 폴더에 있다 — 수식 · 그림도 그 파일로 읽고, 다 쓴 뒤 done_with() 로 지운다.
    shortcut: 두 번째 읽기는 똑바른 스캔 쪽도 다시 읽음(비용 두 배) — 누운 쪽이 있는 문서에서만 생김, 잦아지면 쪽별로"""
    doc, sec, opts = convert(path, ocr_lang)
    cleaned, done = cleaner.clean(doc), scans(doc, path, how_scans)
    if angles := done.get("세울 쪽"):
        upright = Path(tempfile.mkdtemp(prefix="chunking-lab-upright-")) / path.name
        scan_read.upright_copy(path, angles, upright)
        doc, again_sec, opts = convert(upright, ocr_lang)
        cleaned, again = cleaner.clean(doc), scans(doc, upright, how_scans)
        done, sec, path = again | {"세운 쪽": {str(k): v for k, v in angles.items()}, "처음 누운 쪽": done["누운 쪽"]}, sec + again_sec, upright
    return doc, path, cleaned, done, sec, opts


def done_with(read_path: Path, source: Path) -> None:
    """convert_upright 가 만든 세운 사본을 지운다(원본이면 아무것도 안 함)"""
    if read_path != source:
        read_path.unlink(missing_ok=True)
        read_path.parent.rmdir()


def run(doc, path: Path, ocr_lang: list[str] | None, scans_done: dict | None = None) -> dict:
    """export_run 용 — 스캔 쪽 · 수식 · 그림을 모두 claude 로(유료). 스캔 먼저(그림 속 글 채우기가 고친 글을 쓰게). run.json meta 에 그대로 넣는 모양.
    scans_done 을 주면(convert_upright 가 이미 읽음) 스캔 쪽은 다시 읽지 않는다"""
    done = {"scans": scans_done if scans_done is not None else scans(doc, path, "claude")}
    done |= {"formulas": formulas(doc, path, "claude"), "pictures": pictures(doc, path, "claude", ocr_lang)}
    return done | {"ai": ai_used(done["formulas"], done["pictures"], done["scans"])}


def run_all(path: Path, ocr_lang: list[str], convert) -> tuple:
    """export_run 용 한 번에: convert_upright(누운 스캔 쪽은 세워 다시 변환) → 수식 · 그림 → 세운 사본 지우기. (doc, 정리, meta, 변환 초, opts)"""
    doc, read_path, cleaned, scanned, sec, opts = convert_upright(path, ocr_lang, convert)
    try:
        return doc, cleaned, run(doc, read_path, ocr_lang, scanned), sec, opts
    finally:
        done_with(read_path, path)
