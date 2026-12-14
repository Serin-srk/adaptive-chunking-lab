"""조각 F — 문서 특성 분석(규칙 · 무료 · 기록만)"""
import json
import zipfile
from pathlib import Path

import doc_profile
import pipeline

ROOT = Path(__file__).resolve().parent.parent


def test_actual_format_reads_the_bytes_not_the_name(tmp_path):
    pdf, fake, docx = tmp_path / "a.pdf", tmp_path / "b.pdf", tmp_path / "c.docx"
    pdf.write_bytes(b"%PDF-1.7 ...")
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml", "<w/>")
    fake.write_bytes(docx.read_bytes())                      # 이름은 PDF, 속은 워드
    assert doc_profile.actual_format(pdf) == "pdf" and doc_profile.actual_format(docx) == "docx"
    assert doc_profile.actual_format(fake) == "docx"


def test_mixed_language_needs_a_second_script_of_ten_percent():
    ko = "근로기준법은 근로조건의 기준을 정한다 " * 20
    assert doc_profile.language(ko)["main"] == "iso:ko" and not doc_profile.language(ko)["mixed"]
    mixed = doc_profile.language(ko + "The employer shall pay wages in full " * 12)
    assert mixed["mixed"] and mixed["scripts"]["LATIN"] >= 0.10


def test_complexity_counts_rule_signs():
    calm = {"table_share": 0.0, "pictures": 0, "formulas": 0, "depth": 1, "pages": 3, "tokens": 900, "mixed": False, "scan_pages": 0}
    busy = calm | {"table_share": 0.5, "pictures": 9, "formulas": 7, "scan_pages": 2}
    assert doc_profile.complexity(calm)["level"] == "낮음"
    assert doc_profile.complexity(busy) | {} == {"level": "높음", "score": 4, "why": ["표가 많음", "그림 5개 이상", "수식 5개 이상", "스캔 쪽 있음"]}


def test_candidates_come_from_the_ledger_and_only_verified_ones_are_auto():
    got = doc_profile.candidates("clause", ".pdf", 20000)
    assert [c["rule"] for c in got] == ["K1", "C4"]
    assert [c["auto"] for c in got] == [True, False] and got[1]["status"] == "후보"
    assert [c["rule"] for c in doc_profile.candidates("prose", ".xlsx", 20000)] == ["K1", "C7"]
    assert "짧은 문서" in doc_profile.candidates("prose", ".pdf", 50)[0]["note"]


def test_pipeline_records_the_profile_without_changing_the_choice(tmp_path):
    md = tmp_path / "law.md"
    md.write_text("# 법\n\n" + "".join(f"제{i}조 이 법은 근로조건의 기준을 정한다. 사용자는 이를 지켜야 한다.\n\n" for i in range(1, 30)))
    chunks = pipeline.run(md, None, out=tmp_path / "o", how_formulas="docling", how_pictures="none", how_scans="none")
    meta = json.loads(chunks.with_name("law.meta.json").read_text())
    p = meta["profile"]
    assert meta["selection"]["used"] == pipeline.DEFAULT_METHOD           # 후보가 있어도 기본값 그대로(검증 전)
    assert p["file"] == p["file"] | {"ext": ".md", "actual": "text", "match": True}
    assert p["language"]["main"] == "iso:ko" and p["structure"]["clauses"] >= 29 and p["size"]["tokens"] > 0
    assert set(p) >= {"kind", "composition", "scan", "complexity", "parse", "uncertain", "candidates"} and p["ai_used"] is False


def test_text_whose_first_512_bytes_cut_a_korean_letter_is_still_text(tmp_path):
    f = tmp_path / "k.md"
    f.write_text("a" + "가" * 300, encoding="utf-8")       # 1 + 3×170 = 511 → 512번째 바이트가 「가」 가운데
    assert doc_profile.actual_format(f) == "text"
