"""Docling 변환 결과 캐시(조각 P) — 같은 파일 · 같은 설정이면 다시 변환하지 않고 저장한 DoclingDocument 를 읽는다.

열쇠 = 파일 내용 sha256 · docling · docling-core 판 · OCR 언어 · OCR 읽는 규칙 판 · 쪽 그림 배율 · 확장자(제목 단계 추정을 주면 캐시 안 씀).
저장 = DoclingDocument 전부(쪽 그림 포함 — 스캔 · 수식 · 그림 AI 가 그대로 씀) + 고른 OCR 엔진 이름(meta 의 ocr_engine 이 같게).
실측(2026-11-28): 저장 → 다시 읽기가 export_to_dict 까지 같음 · 본문 글 같음 · 쪽 그림 크기 같음.
자리 `CHUNKING_LAB_DOCLING_CACHE`(기본 ~/.cache/chunking-lab/docling · 저장소 밖 · 첫 변환 때 생김) · `off` 면 안 씀.
여러 프로세스가 같은 파일을 쓰면 임시 파일 → 바꿔치기(os.replace)라 반쯤 쓴 파일을 읽지 않음.
"""

import hashlib
import importlib.metadata as meta
import json
import os
import tempfile
import time
from pathlib import Path

from docling_core.types.doc import DoclingDocument

import convert_docling
import html_chrome

CACHE = os.environ.get("CHUNKING_LAB_DOCLING_CACHE", str(Path.home() / ".cache" / "chunking-lab" / "docling"))
LAST: dict = {}  # 마지막 변환이 캐시에서 왔나 — pipeline meta 의 convert_cache


def key(path: Path, ocr_lang: list[str]) -> str:
    parts = [meta.version("docling"), meta.version("docling-core"), json.dumps(sorted(ocr_lang or [])),
             str(convert_docling.IMAGES_SCALE), path.suffix.lower(), f"classify={convert_docling.CLASSIFY_PICTURES}"]  # 그림 분류를 켜면 다른 문서
    parts += [html_chrome.VERSION] if path.suffix.lower() in html_chrome.SUFFIXES else []  # 웹 페이지 틀 규칙이 바뀌면 다른 문서
    parts += [convert_docling.ORIENT] if path.suffix.lower() in convert_docling.IMAGE_SUFFIXES else []  # 그림 방향 고치기가 바뀌면 다른 문서
    parts += [convert_docling.OCR_RULE] if path.suffix.lower() in convert_docling.OCR_SUFFIXES else []  # OCR 읽는 규칙이 바뀌면 다른 문서
    return hashlib.sha256(path.read_bytes() + "|".join(parts).encode()).hexdigest()


def cached(convert):
    """convert(path, ocr_lang, headings=None) → (doc, 초, opts) 와 같은 모양 · 캐시를 끼움"""
    def run(path: Path, ocr_lang: list[str], headings=None):
        if CACHE == "off" or headings is not None:
            LAST.update(hit=False, used=False)
            return convert(path, ocr_lang, headings)
        saved = Path(CACHE) / f"{key(path, ocr_lang)}.json"
        start = time.perf_counter()
        try:  # 다른 실행의 캐시 정리가 막 지웠으면 캐시 없음으로
            data = json.loads(saved.read_text(encoding="utf-8"))
            saved.touch()  # 수정 시각 = 마지막 사용(cache_trim 이 오래 안 쓴 것부터 지움)
        except FileNotFoundError:
            data = None
        if data is not None:
            convert_docling._ocr_picked[:] = data["ocr"]
            convert_docling.PARTIAL.clear()  # 캐시에는 다 된 변환만 있음 — 앞 변환(같은 문서의 누운 쪽 전)의 경고가 남지 않게
            LAST.update(hit=True, used=True, first_sec=data["sec"])
            return DoclingDocument.model_validate(data["doc"]), round(time.perf_counter() - start, 1), convert_docling.options(path, ocr_lang)
        doc, sec, opts = convert(path, ocr_lang, headings)
        if convert_docling.PARTIAL:  # 일부 쪽만 변환됨 — 다음 실행이 빠진 채로 다시 쓰지 않게 저장 안 함
            LAST.update(hit=False, used=False)
            return doc, sec, opts
        saved.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=saved.parent, suffix=".tmp", delete=False, encoding="utf-8") as f:
            json.dump({"doc": doc.export_to_dict(), "sec": sec, "ocr": list(convert_docling._ocr_picked)}, f, ensure_ascii=False)
        os.replace(f.name, saved)
        LAST.update(hit=False, used=True)
        return doc, sec, opts
    return run
