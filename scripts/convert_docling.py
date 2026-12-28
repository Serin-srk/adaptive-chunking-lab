"""Docling 변환(엔진 쪽 · 2026-11-29 R4b · export_run.py 에서 떼어 냄 — 파일 300줄 상한 · 엔진/실험 나누기의 첫걸음).
형식에 맞는 변환 설정(쪽 그림 · OCR 언어 · 그림 분류) · 고른 OCR 엔진 기록. export_run 의 이름으로도 부를 수 있게 다시 내보냄
(단 CLASSIFY_PICTURES 는 이 모듈의 값을 바꿔야 함)."""
import os
from importlib import metadata as meta
import time
from io import BytesIO
from pathlib import Path

from docling.datamodel.base_models import ConversionStatus, DocumentStream, InputFormat
from docling.datamodel.pipeline_options import ConvertPipelineOptions, PdfPipelineOptions, RapidOcrOptions
from docling.document_converter import (DocumentConverter, ExcelFormatOption, HTMLFormatOption, ImageFormatOption, PdfFormatOption,
                                         PowerpointFormatOption, WordFormatOption)

import pypdfium2 as pdfium
from rapidocr import RapidOCR

import html_chrome
from metrics import chars

IMAGES_SCALE = 1.5
OCR_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}  # OCR 언어가 필요한 형식(lang_guess.IMAGES + PDF)
IMAGE_SUFFIXES = OCR_SUFFIXES - {".pdf"}
ORIENT = "orient-v3"  # 그림 파일 방향 고치기 판 — 바꾸면 변환 캐시가 새로 만들어짐(convert_cache.key)
OCR_RULE = "tall-flip-v1"  # OCR 읽는 규칙 판(아래 _flip_tall) — 바꾸면 PDF · 그림 변환 캐시가 새로 만들어짐(convert_cache.key)
OCR = "rapidocr with onnxruntime"  # 늘 이 엔진 — 2026-12-28 전에는 Docling 자동 선택이 이것을 골랐음(기록 글은 그대로)
_ocr_picked: list[str] = []
PARTIAL: list[str] = []  # 마지막 변환이 일부 쪽만 됐으면 까닭(Docling 오류 글) — pipeline 이 경고로 · 캐시는 안 함


_crop, _flip = RapidOCR.crop_text_regions, RapidOCR.cls_and_rotate


def _crop_marking_tall(self, image, boxes):
    def side(box, i, j):
        return ((box[i][0] - box[j][0]) ** 2 + (box[i][1] - box[j][1]) ** 2) ** 0.5
    self.tall = [i for i, b in enumerate(boxes) if side(b, 0, 3) >= 1.5 * side(b, 0, 1)]  # RapidOCR 이 눕혀 읽는 기준과 같음
    return _crop(self, image, boxes)


def _flip_tall(self, crops):
    """거꾸로 된 줄 뒤집기를 세로로 긴 줄(차트 세로축 글씨)에만 — 긴 가로줄은 192픽셀로 눌러 보고 거꾸로라고 오해해 깨뜨림
    (한국어 스캔 글자 약 23% 를 잃었음 · T58). 쪽 전체가 거꾸로 · 누운 것은 detect_orientation 이 맡음(세로줄이 절반 이상이면 그쪽에)"""
    tall = self.tall if 2 * len(self.tall) < len(crops) else []
    flipped, result = _flip(self, [crops[i] for i in tall] or crops[:1])  # 세로줄이 없어도 RapidOCR 은 판단 결과 하나를 기대함
    for i, image in zip(tall, flipped):
        crops[i] = image
    return crops, result


RapidOCR.crop_text_regions, RapidOCR.cls_and_rotate = _crop_marking_tall, _flip_tall  # shortcut: RapidOCR 3 의 함수 둘을 바꿔 끼움 — 판을 올리면 다시 확인


def ocr_engine() -> str:
    """마지막 convert() 에서 실제로 고른 OCR 엔진과 판 — 기록에 「auto」 대신 남긴다."""
    if not _ocr_picked:
        return "기록 없음(이 변환은 OCR 엔진을 만들지 않음)"
    found = []
    for pkg in ("rapidocr", "onnxruntime"):
        try:
            found.append(f"{pkg} {meta.version(pkg)}")
        except meta.PackageNotFoundError:  # 깔리지 않음 — 빼지 않고 적음(R4 #21)
            found.append(f"{pkg} 없음")
    return f"{_ocr_picked[-1]} ({', '.join(found)})"
# OCR 언어는 문서마다 --ocr-lang 값(iso:ko · iso:en …). 지정 안 하면 엔진 기본(중국어·영어)이 골라져
# 한국어가 깨지고(2026-11-24 실측), 한국어로 고정하면 영어 스캔이 깨진다(영어 재무제표 스캔 실측: 뒤집힌 글자 · £→f).

DOC_TIMEOUT = float(os.environ.get("CHUNKING_LAB_DOC_TIMEOUT", "1800"))  # 초 · PDF · 그림 파일 변환 한 번(실측 R26 466쪽 약 16분 · F10 스캔 100쪽 약 10분) — 넘으면 오류 → 글만 뽑기(F1) · 2026-11-30 S2
CLASSIFY_PICTURES = False  # Docling 그림 분류 모델(DocumentFigureClassifier) — 파이프라인이 모델이 있을 때만 켬(조각 R4b) · 실험 내보내기는 끔


def _ocr_options(ocr_lang: list[str]) -> RapidOcrOptions:
    return RapidOcrOptions(backend="onnxruntime", lang=ocr_lang, detect_orientation=True)


def options(path: Path, ocr_lang: list[str], headings=None):
    """변환 설정 — PDF · 그림 파일만(쪽 그림 · OCR 언어) · 나머지는 None(Docling 형식 기본, 그림 분류를 켜면 그것만) · 변환 캐시도 같은 값을 씀"""
    if path.suffix.lower() not in OCR_SUFFIXES:
        return ConvertPipelineOptions(do_picture_classification=True) if CLASSIFY_PICTURES else None
    opts = PdfPipelineOptions(generate_page_images=True, images_scale=IMAGES_SCALE, ocr_options=_ocr_options(ocr_lang),
                              do_picture_classification=CLASSIFY_PICTURES, document_timeout=DOC_TIMEOUT)
    if headings is not None:
        opts.heading_hierarchy_options = headings
    return opts


def orientation(path: Path, ocr_lang: list[str]) -> int:
    """그림 파일이 누운 각도(0 · 90 · 180 · 270) — Docling 방향 감지와 같은 규칙(글 줄 절반 넘게 또렷하지 않으면 다른 방향을 읽어
    또렷한 글이 두 배 넘는 방향). Docling 옵션을 켜기만 하면 글자만 세우고 배치 판단은 누운 그림을 봐서 거꾸로 된 글이 「꼬리말」로 빠짐(2026-12-10)"""
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.models.stages.ocr.rapid_ocr_model import RapidOcrModel
    from PIL import Image
    from picture_read import on_white
    model = RapidOcrModel(enabled=True, artifacts_path=None, accelerator_options=AcceleratorOptions(),
                          options=_ocr_options(ocr_lang))
    image = on_white(Image.open(path))
    return model._read_upright(image, model._read(image) or [])[1]  # shortcut: Docling 2.152 의 비공개 함수 — docling 판을 올리면 다시 확인


def turned(path: Path, turn: int) -> BytesIO:
    """세운 사본(PNG · 메모리) — 원본 파일은 그대로. Docling 이 고른 각도는 rotate(-각도) 로 세움"""
    from PIL import Image
    buf = BytesIO()
    Image.open(path).rotate(-turn, expand=True).save(buf, format="PNG")
    buf.seek(0)
    return buf


def convert(path: Path, ocr_lang: list[str], headings=None):
    """확장자에 맞게 Docling 이 변환한다. PDF · 그림 파일만 쪽 그림·OCR 언어 설정을 준다(그림 파일도 OCR 하므로 — 2026-11-28 전에는 엔진 기본 모델).
    headings = Docling HeadingHierarchyOptions(제목 단계 추정) — None 이면 Docling 기본(끔, 모든 제목 1단계)."""
    opts = options(path, ocr_lang, headings)
    paged = {InputFormat.PDF: PdfFormatOption(pipeline_options=opts), InputFormat.IMAGE: ImageFormatOption(pipeline_options=opts)}
    simple = {InputFormat.DOCX: WordFormatOption(pipeline_options=opts), InputFormat.PPTX: PowerpointFormatOption(pipeline_options=opts),
              InputFormat.HTML: HTMLFormatOption(pipeline_options=opts), InputFormat.XLSX: ExcelFormatOption(pipeline_options=opts)}
    converter = DocumentConverter(format_options=(paged if isinstance(opts, PdfPipelineOptions) else simple) if opts else None)
    _ocr_picked[:] = [OCR] if isinstance(opts, PdfPipelineOptions) else []
    start = time.perf_counter()
    if path.suffix.lower() in html_chrome.SUFFIXES:  # 웹 페이지 틀(메뉴 · 곁 칸)은 Docling 이 읽지 않게(P18) · 원본 파일은 그대로
        data, _ = html_chrome.hide(path.read_bytes())
        result = converter.convert(DocumentStream(name=path.name, stream=BytesIO(data)))
    elif path.suffix.lower() in IMAGE_SUFFIXES and (turn := orientation(path, ocr_lang)):
        result = converter.convert(DocumentStream(name=path.name, stream=turned(path, turn)))
        _ocr_picked.append(f"{OCR} · 그림을 {turn}도 세워 읽음")  # meta 의 ocr_engine
    else:
        result = converter.convert(path)
    if result.has_timeout_errors():  # Docling 은 반쯤 된 문서를 「일부 성공」으로 돌려줌 — 다 된 것처럼 자르지 않게(캐시에도 안 남음)
        raise TimeoutError(f"Docling 변환 {DOC_TIMEOUT:.0f}초 넘음 — 일부 쪽만 변환됨(CHUNKING_LAB_DOC_TIMEOUT)")
    PARTIAL[:] = [f"{e.module_name}: {e.error_message}"[:200] for e in result.errors][:5] if result.status == ConversionStatus.PARTIAL_SUCCESS else []  # 다른 까닭으로 일부 쪽만 — 알리고 캐시 안 함
    return result.document, round(time.perf_counter() - start, 1), opts


def pdf_chars(path: Path) -> int | None:
    """PDF 글자층 글자 수 (OCR 몫 추정용). PDF 가 아니면 None — 다른 형식은 글자층이란 게 없다(2026-12-13 export_run 에서 옮김)."""
    if path.suffix.lower() != ".pdf":
        return None
    doc = pdfium.PdfDocument(path)
    try:
        return sum(chars(page.get_textpage().get_text_bounded()) for page in doc)
    finally:
        doc.close()
