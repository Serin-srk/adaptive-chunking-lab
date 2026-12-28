"""스캔의 긴 한국어 줄을 거꾸로라고 오해해 버리지 않나(2026-12-28 · 내부 기록) — 무료"""
from pathlib import Path

import numpy
import pytest
from PIL import Image, ImageDraw, ImageFont

import convert_docling
import convert_cache
from metrics import chars

FONT = Path("/System/Library/Fonts/AppleSDGothicNeo.ttc")
LINES = ["제1조(목적) 이 규정은 마을 도서관의 자료를 빌리고 돌려주는 데 필요한 사항을 정함을 목적으로 한다.",
         "② 관장은 이용자가 자료를 효율적으로 찾을 수 있도록 서가 배치와 안내 표지를 정비하여야 한다.",
         "③ 제1항 및 제2항에 따른 대출 기간은 14일로 하며 예약자가 없으면 한 번만 7일을 늘릴 수 있다.",
         "제2조(연체) 돌려줄 날을 넘긴 이용자에게는 넘긴 날수만큼 새 자료를 빌려 주지 아니할 수 있다."] * 4


def page(tmp_path: Path, turn: int = 0) -> Path:
    image = Image.new("RGB", (1786, 1500), "white")
    draw, font = ImageDraw.Draw(image), ImageFont.truetype(str(FONT), 32)
    for i, line in enumerate(LINES):
        draw.text((130, 100 + i * 80), line, font=font, fill="black")
    image.rotate(turn, expand=True).save(path := tmp_path / f"scan{turn}.pdf", resolution=216)
    return path


@pytest.mark.skipif(not FONT.exists(), reason="맥의 한글 글꼴로 그림")
@pytest.mark.parametrize("turn", [0, 180])
def test_long_korean_lines_of_a_scan_are_kept(tmp_path, turn):
    got = " ".join(t.text for t in convert_docling.convert(page(tmp_path, turn), ["iso:ko"])[0].texts)
    assert chars(got) > 0.97 * chars(" ".join(LINES))
    assert convert_docling.ocr_engine().startswith("rapidocr with onnxruntime (rapidocr ")


class AlwaysFlips:
    """모든 줄을 거꾸로라고 하는 가짜 판단"""
    def __call__(self, crops):
        from rapidocr.ch_ppocr_cls.utils import TextClsOutput
        return TextClsOutput(img_list=[numpy.rot90(c, 2) for c in crops], cls_res=[("180", 1.0)] * len(crops))


@pytest.mark.parametrize("tall, flipped", [(1, 1), (3, 0)])  # 세로줄 셋이면 절반 넘음 — 쪽이 누운 것이라 뒤집지 않음
def test_only_tall_lines_may_be_flipped(tall, flipped):
    from rapidocr import RapidOCR
    reader = RapidOCR.__new__(RapidOCR)
    reader._load_cls_model = lambda: AlwaysFlips()
    wide, high = [[0, 0], [90, 0], [90, 10], [0, 10]], [[0, 0], [10, 0], [10, 90], [0, 90]]
    boxes = numpy.array([wide, wide] + [high] * tall, dtype=numpy.float32)
    crops = reader.crop_text_regions(numpy.random.default_rng(0).integers(0, 255, (100, 100, 3), numpy.uint8), boxes)
    out, _ = reader.cls_and_rotate(list(crops))
    assert [not numpy.array_equal(a, b) for a, b in zip(crops, out)] == [False, False] + [bool(flipped)] * tall


def test_new_ocr_rule_does_not_reuse_old_conversions(tmp_path, monkeypatch):
    for name, same in (("a.pdf", False), ("a.docx", True)):
        (path := tmp_path / name).write_bytes(b"x")
        before = convert_cache.key(path, ["iso:ko"])
        monkeypatch.setattr(convert_docling, "OCR_RULE", "다른 판", raising=False)
        assert (convert_cache.key(path, ["iso:ko"]) == before) is same
        monkeypatch.undo()
