import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import scan_read  # noqa: E402
from docling_core.types.doc import (BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem,  # noqa: E402
                                    Size, TableCell, TableData)


def make_doc():
    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=200, height=100))
    prov = lambda l, t, r, b: ProvenanceItem(page_no=1, bbox=BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.TOPLEFT), charspan=(0, 1))
    doc.add_text(label=DocItemLabel.TEXT, text="도구를실행할 0를", prov=prov(0, 0, 100, 10))
    doc.add_text(label=DocItemLabel.TEXT, text="  ", prov=prov(0, 20, 100, 30))  # 빈 글 — 목록에 안 넣음
    cell = lambda text, c: TableCell(text=text, bbox=BoundingBox(l=c * 50, t=50, r=c * 50 + 50, b=60, coord_origin=CoordOrigin.TOPLEFT),
                                     start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=c, end_col_offset_idx=c + 1)
    doc.add_table(data=TableData(num_rows=1, num_cols=2, table_cells=[cell("2O24", 0), cell("", 1)]), prov=prov(0, 50, 100, 60))
    return doc


@pytest.fixture
def scan_pdf(tmp_path):
    path = tmp_path / "scan.pdf"
    Image.new("RGB", (200, 100), "white").save(path)  # 글자층 없는 그림 PDF = 스캔 쪽
    return path


def test_parse_reads_orientation_fences_and_missing_line():
    assert scan_read.parse('ORIENTATION: upright\n```json\n{"1": "a", "2": 3}\n```') == (False, {"1": "a"})
    assert scan_read.parse('{"1": "rotated text"}') == (False, {"1": "rotated text"})  # 방향 줄 없음 → 똑바름
    assert scan_read.parse("ORIENTATION: rotated\n{}")[0] is True
    with pytest.raises(ValueError):
        scan_read.parse("ORIENTATION: upright\nsorry, I can't")


def test_listing_numbers_boxes_and_skips_empty():
    doc = make_doc()
    items = scan_read.cells(doc, 1)
    assert [it.text for it, _ in items] == ["도구를실행할 0를", "2O24"]  # 빈 글 · 빈 표 칸은 뺌
    assert scan_read.listing(doc, 1, items).splitlines() == ["1\t[0, 0, 500, 100]\t도구를실행할 0를", "2\t[0, 500, 250, 600]\ttable row 1 col 1\t2O24"]


def test_read_scans_replaces_text_only_and_keeps_elements(scan_pdf):
    doc = make_doc()
    refs = [t.self_ref for t in doc.texts]
    asked = []
    ask = lambda image, prompt: asked.append(prompt) or 'ORIENTATION: upright\n{"1": "도구를 실행할 Pod를", "2": "2024", "9": "x"}'
    out = scan_read.read_scans(doc, scan_pdf, ask)
    assert [t.self_ref for t in doc.texts] == refs and doc.texts[0].text == "도구를 실행할 Pod를"
    assert doc.tables[0].data.grid[0][0].text == "2024" and doc.tables[0].data.grid[0][1].text == ""
    assert {k: out[k] for k in ("스캔 쪽", "읽은 쪽", "칸", "바꾼 칸", "숫자 바뀐 칸", "실패")} == \
        {"스캔 쪽": 1, "읽은 쪽": 1, "칸": 2, "바꾼 칸": 2, "숫자 바뀐 칸": 2, "실패": 0}
    assert len(asked) == 1 and "2O24" in asked[0]


@pytest.mark.parametrize("reply, key, n", [("ORIENTATION: rotated\n{\"1\": \"x\"}", "누운 쪽", 1),
                                           ("ORIENTATION: upright\nnot json", "못 읽은 칸", 2)])  # 2칸 ≤ MIN_SPLIT — 더 안 나눔
def test_rotated_or_broken_reply_keeps_ocr(scan_pdf, reply, key, n):
    doc = make_doc()
    out = scan_read.read_scans(doc, scan_pdf, lambda image, prompt: reply)
    assert out[key] == n and out["바꾼 칸"] == 0 and doc.texts[0].text == "도구를실행할 0를"


def test_api_error_fails_the_page_and_keeps_ocr(scan_pdf):
    def ask(image, prompt):
        raise RuntimeError("400 Output blocked by content filtering policy")
    doc = make_doc()
    out = scan_read.read_scans(doc, scan_pdf, ask)
    assert out["실패"] == 1 and out["나눠 물음"] == 0 and doc.texts[0].text == "도구를실행할 0를"


def test_cut_off_answer_is_asked_again_in_halves(scan_pdf, monkeypatch):
    monkeypatch.setattr(scan_read, "MIN_SPLIT", 1)
    doc, prompts = make_doc(), []

    def ask(image, prompt):  # 두 칸을 한 번에 물으면 답이 중간에 끊김(2026-11-27 부록 A) · 한 칸씩은 됨
        prompts.append(prompt)
        if "2O24" in prompt and "도구를" in prompt:
            return 'ORIENTATION: upright\n{"1": "도구를 실행할 때를", "2": "20'
        return 'ORIENTATION: upright\n{"1": "' + ("2024" if "2O24" in prompt else "도구를 실행할 때를") + '"}'
    out = scan_read.read_scans(doc, scan_pdf, ask)
    assert len(prompts) == 3 and out["나눠 물음"] == 1 and out["못 읽은 칸"] == 0 and out["실패"] == 0
    assert [(c["page"], c["before"], c["after"]) for c in out["바꾼 내용"]] == [(1, "도구를실행할 0를", "도구를 실행할 때를"), (1, "2O24", "2024")]
    assert out["바꾼 내용"][0]["box"] == [0, 0, 500, 100]                   # 목록과 같은 천분율 자리
    assert doc.texts[0].text == "도구를 실행할 때를" and doc.tables[0].data.grid[0][0].text == "2024" and out["바꾼 칸"] == 2


def test_scan_pages_counts_letters_not_symbols():
    class Page:
        def __init__(self, text): self.text = text
        def get_textpage(self): return self
        def get_text_bounded(self): return self.text
    pages = [Page("본문 글자가 충분히 많은 쪽입니다 스무 자를 넘깁니다"), Page("- 3 -" + " ·" * 15), Page(""), Page("Página número veinte y más letras")]
    assert scan_read.scan_pages(pages) == [2, 3]  # 쪽 번호 · 기호만 있는 쪽도 스캔 · 다른 언어 글자도 셈


def test_enrich_scans_skips_without_key_or_pdf(monkeypatch, scan_pdf):
    import enrich
    monkeypatch.setattr("enrich.has_key", lambda what, role: None)
    assert enrich.scans(make_doc(), scan_pdf, "claude") == {"읽기": "안 함(Claude 키 없음)"}
    assert enrich.scans(make_doc(), Path("a.docx"), "claude") == {"읽기": "안 함"}
    assert enrich.scans(make_doc(), scan_pdf, "none") == {"읽기": "안 함"}
    assert enrich.ai_used({}, {}, {"모델": "claude-haiku-5-5 high", "읽은 쪽": 2}) == {"스캔 쪽 읽기": "claude-haiku-5-5 high"}
    assert enrich.ai_used({}, {}, {"모델": "claude-haiku-5-5 high", "읽은 쪽": 0}) == {}


def test_missing_or_empty_answer_keeps_ocr(scan_pdf):
    doc = make_doc()
    out = scan_read.read_scans(doc, scan_pdf, lambda image, prompt: 'ORIENTATION: upright\n{"1": "  "}')
    assert out["바꾼 칸"] == 0 and doc.texts[0].text == "도구를실행할 0를" and doc.tables[0].data.grid[0][0].text == "2O24"


def test_many_cells_are_asked_in_batches(scan_pdf, monkeypatch):
    monkeypatch.setattr(scan_read, "BATCH", 1)
    doc, prompts = make_doc(), []
    ask = lambda image, prompt: prompts.append(prompt) or 'ORIENTATION: upright\n{"1": "' + ("가나" if len(prompts) == 1 else "2024") + '"}'
    out = scan_read.read_scans(doc, scan_pdf, ask)
    assert len(prompts) == 2 and "2O24" not in prompts[0] and "2O24" in prompts[1]  # 묶음마다 번호가 1부터
    assert doc.texts[0].text == "가나" and doc.tables[0].data.grid[0][0].text == "2024" and out["바꾼 칸"] == 2


def test_rotated_page_gets_the_one_upright_angle(scan_pdf, monkeypatch):
    calls = []
    yes_on = lambda turn: lambda image, prompt: calls.append(prompt) or ("yes" if len(calls) == turn else "no")
    assert scan_read.upright_angle(Image.new("RGB", (4, 2)), yes_on(2)) == 90       # 0 · 90 · 180 · 270 순서로 묻고 둘째만 「예」
    assert scan_read.upright_angle(Image.new("RGB", (4, 2)), lambda image, prompt: "yes") == 0  # 넷 다 「예」면 안 돌림
    monkeypatch.setattr(scan_read, "upright_angle", lambda image, ask: 90)
    doc = make_doc()
    out = scan_read.read_scans(doc, scan_pdf, lambda image, prompt: 'ORIENTATION: rotated\n{"1": "x"}')
    assert out["누운 쪽"] == 1 and out["세울 쪽"] == {1: 90} and doc.texts[0].text == "도구를실행할 0를"  # 고치지 않고 각도만


def test_upright_copy_turns_only_the_named_page_the_right_way(tmp_path):
    import pypdfium2
    img = Image.new("RGB", (200, 100), "white")
    img.paste((0, 0, 0), (0, 0, 40, 20))            # 검은 네모는 왼쪽 위
    src, out = tmp_path / "s.pdf", tmp_path / "u.pdf"
    img.save(src)
    scan_read.upright_copy(src, {1: 90}, out)       # 반시계 90° 로 세워야 하는 쪽
    page = pypdfium2.PdfDocument(out)[0].render(scale=1).to_pil().convert("L")
    want = img.rotate(90, expand=True).convert("L")
    assert page.size == want.size == (100, 200)
    dark = lambda im: next((x, y) for y in range(im.size[1]) for x in range(im.size[0]) if im.getpixel((x, y)) < 100)
    assert abs(dark(page)[0] - dark(want)[0]) <= 2 and abs(dark(page)[1] - dark(want)[1]) <= 2


def test_pages_are_never_rendered_at_the_same_time(tmp_path, monkeypatch):
    """pypdfium2 는 스레드에 안전하지 않음 — 일꾼 스레드끼리 쪽을 동시에 그리면 안 됨
    (2026-11-27 큰 스캔 PDF 159쪽 · 스캔 2쪽을 동시에 그리다 Segmentation fault)"""
    import threading
    import time

    import pypdfium2
    path = tmp_path / "scan2.pdf"
    Image.new("RGB", (200, 100), "white").save(path, save_all=True, append_images=[Image.new("RGB", (200, 100), "white")] * 3)
    doc = make_doc()
    for n in (2, 3, 4):
        doc.add_page(page_no=n, size=Size(width=200, height=100))
    monkeypatch.setattr(scan_read, "cells", lambda d, page_no: ["칸"])
    monkeypatch.setattr(scan_read, "listing", lambda *a: "")
    monkeypatch.setattr(scan_read, "apply", lambda part, got: [])
    busy, most, render = [0], [0], pypdfium2.PdfPage.render

    def slow(self, *a, **k):
        busy[0] += 1
        most[0] = max(most[0], busy[0])
        time.sleep(0.05)
        busy[0] -= 1
        return render(self, *a, **k)
    monkeypatch.setattr(pypdfium2.PdfPage, "render", slow)
    out = scan_read.read_scans(doc, path, lambda image, prompt: 'ORIENTATION: upright\n{"1": "x"}')
    assert out["읽은 쪽"] == 4 and most[0] == 1


def test_numbers_the_ai_dropped_are_put_back_but_corrections_are_not():
    from types import SimpleNamespace as NS
    rows = [("Asimismo, la 60513 variable de asignación", "Asimismo, la variable de asignación"),   # 엉뚱한 칸에 끼어 있던 숫자 — 지워짐
            ("Total 3,634", "Total 3,684"),                                                       # 한 자리 고침 — 되살리지 않음
            ("numerales 5.5.13,5.5.14", "numerales 5.5.13, 5.5.14"),                              # 모양만 바뀜
            ("folio 412021 y 397093", "folio y 397093")]                                          # 397093 은 남음 · 412021 만
    items = [(NS(text=after), None) for _, after in rows]
    changed = [(it, {"before": before, "after": after}) for (it, _), (before, after) in zip(items, rows)]
    assert scan_read.keep_numbers(items, changed) == 2
    assert [it.text for it, _ in items] == ["Asimismo, la variable de asignación 60513", "Total 3,684",
                                            "numerales 5.5.13, 5.5.14", "folio y 397093 412021"]
    assert changed[0][1]["kept"] == ["60513"] and changed[0][1]["after"].endswith("60513") and "kept" not in changed[1][1]


def test_a_number_still_elsewhere_on_the_page_is_not_repeated():
    from types import SimpleNamespace as NS
    moved, other = NS(text="Asimismo, la variable"), NS(text="CEL 60513")       # AI 가 숫자를 제 칸으로 옮김
    assert scan_read.keep_numbers([(moved, None), (other, None)], [(moved, {"before": "la 60513 variable", "after": moved.text})]) == 0
    assert moved.text == "Asimismo, la variable"


def test_read_scans_puts_back_a_dropped_number_and_logs_it(scan_pdf):
    doc = make_doc()
    doc.texts[0].text = "la 60513 variable"
    out = scan_read.read_scans(doc, scan_pdf, lambda image, prompt: 'ORIENTATION: upright\n{"1": "la variable", "2": "2024"}')
    assert out["되살린 숫자"] == 1 and doc.texts[0].text == "la variable 60513"
    log = {c["before"]: c for c in out["바꾼 내용"]}
    assert log["la 60513 variable"]["after"] == "la variable 60513" and log["la 60513 variable"]["kept"] == ["60513"]


def test_image_file_is_read_like_a_scan_page(monkeypatch, tmp_path):
    """그림 파일(png)도 스캔 쪽처럼 AI 가 글을 고침 — 원본 그림을 세우고 · 키워 PDF 로 감싸 같은 길(2026-12-11).
    Docling 쪽 그림(dpi 탓에 작음)이 아니라 원본 그림을 보냄 · 누운 원본은 쪽 그림과 같은 방향으로 세움"""
    import enrich
    from docling_core.types.doc import ImageRef
    from PIL import ImageDraw
    upright = Image.new("RGB", (3000, 1500), "white")
    ImageDraw.Draw(upright).rectangle((0, 0, 600, 300), fill="black")  # 왼쪽 위 검은 칸 — 방향 표시
    upright.rotate(90, expand=True).save(tmp_path / "사진.png")  # 원본 파일은 누움(1500 × 3000) · 한도보다 커서 키우지 않음
    doc = make_doc()
    doc.pages[1].image = ImageRef.from_pil(upright.resize((300, 150)), dpi=108)  # Docling 쪽 그림 — 세운 것 · 원본보다 작음
    seen = []
    monkeypatch.setattr("enrich.has_key", lambda what, role: "k")
    monkeypatch.setattr(scan_read.ai, "asker", lambda role: lambda image, prompt: seen.append(image) or 'ORIENTATION: upright\n{"1": "도구를 실행할 Pod를"}')
    out = enrich.scans(doc, tmp_path / "사진.png", "claude")
    assert (out["읽은 쪽"], out["바꾼 칸"], out["세울 쪽"]) == (1, 1, {})
    assert doc.texts[0].text == "도구를 실행할 Pod를"
    assert [im.size for im in seen] == [(3000, 1500)]  # 쪽 그림(300 × 150)이 아니라 원본을 세워 보냄
    assert seen[0].getpixel((50, 50))[0] < 64 and seen[0].getpixel((2900, 1400))[0] > 192  # 검은 칸이 왼쪽 위 = 세운 방향


def test_fill_grows_small_pictures_to_the_model_limit_only():
    small = scan_read.fill(Image.new("RGB", (595, 841)))
    w, h = small.size
    assert w > 595 * 2 and -(-w // 28) * -(-h // 28) <= scan_read.TOKENS and -(-h // 28) * 28 <= scan_read.EDGE
    big = Image.new("RGB", (2294, 3000))
    assert scan_read.fill(big) is big  # 이미 한도보다 크면 그대로(API 가 줄임)


def test_a_page_that_fails_part_way_keeps_all_its_ocr_text(scan_pdf, monkeypatch):
    """앞 묶음은 답했는데 다음 묶음에서 끊기면 — 앞 묶음 고침도 문서에 남기지 않음(기록 없이 바뀐 글이 남지 않게 · R4 #3)"""
    monkeypatch.setattr(scan_read, "BATCH", 1)
    calls = []

    def ask(image, prompt):
        calls.append(1)
        if len(calls) == 2:
            raise ConnectionError("끊김")
        return 'ORIENTATION: upright\n{"1": "가나"}'
    doc = make_doc()
    out = scan_read.read_scans(doc, scan_pdf, ask)
    assert out["실패"] == 1 and out["바꾼 칸"] == 0 and out["바꾼 내용"] == []
    assert doc.texts[0].text == "도구를실행할 0를"
