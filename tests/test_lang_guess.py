"""OCR 언어 자동 판별(lang_guess) · 파이프라인 연결(pipeline.ocr_language) 시험"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import lang_guess  # noqa: E402
import pipeline  # noqa: E402

EN = "The Authority may at any time revoke the licence by giving no less than thirty days notice to the licensee. " * 2


@pytest.mark.parametrize("text, tag", [
    ("가상시립도서관 자료대출 사무처리규정 제정 1988년 관장결재 Example Records Office 가상기록센터 " * 3, "iso:ko"),
    ("これは日本語の文章です。東京で会議が開かれました。" * 4, "iso:ja"),
    ("中华人民共和国国务院关于金融市场稳定的通知" * 4, "iso:zh-Hans"),
    ("Министерство энергетики Российской Федерации объявило" * 2, "iso:ru"),
    ("تحسين الإنتاجية وحل المشكلات من خلال البرمجة بلغة" * 3, "iso:ar"),
    ("Bases de Licitación de la Subasta de Largo Plazo para el año en el que la señal " * 2, "iso:es"),
    ("Die Schweizer Zeitung berichtet über größere Änderungen für Bürger und Gemeinden " * 2, "iso:de"),
    (EN, "iso:en"),
])
def test_guess_by_script_and_marks(text, tag):
    assert lang_guess.guess(text)[0] == tag


def test_names_in_long_english_stay_english():
    assert lang_guess.guess(EN * 20 + " Señor Müller Rüschlikon")[0] == "iso:en"  # 표시 글자 비율이 0.3% 아래


def test_spanish_accents_without_enye():
    assert lang_guess.guess("Constancia de Precalificación para la Oferta de Venta, opción económica " * 2)[0] == "iso:es"


def test_too_short_is_unknown():
    tag, why = lang_guess.guess("Native Boxed")
    assert tag is None and "50자" in why["까닭"]


def test_given_language_wins(monkeypatch):
    monkeypatch.setattr(lang_guess, "detect", lambda *a: pytest.fail("준 값이 있으면 판별하지 않음"))
    assert pipeline.ocr_language(Path("a.pdf"), ["iso:ko"]) == (["iso:ko"], None)


def test_no_ocr_formats_are_left_alone():
    assert pipeline.ocr_language(Path("a.docx"), None) == (None, None)


def test_detected_language_is_used_and_recorded(monkeypatch):
    monkeypatch.setattr(lang_guess, "detect", lambda path, convert: ("iso:es", {"어디서": "PDF 글자층"}))
    assert pipeline.ocr_language(Path("a.pdf"), None) == (["iso:es"], {"어디서": "PDF 글자층"})


def test_unknown_language_stops(monkeypatch):
    monkeypatch.setattr(lang_guess, "detect", lambda path, convert: (None, {"어디서": "못 정함"}))
    with pytest.raises(SystemExit, match="--ocr-lang"):
        pipeline.ocr_language(Path("scan.png"), None)
