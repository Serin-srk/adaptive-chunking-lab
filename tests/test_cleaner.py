import sys
from pathlib import Path

from docling.chunking import HierarchicalChunker
from docling_core.types.doc import BoundingBox, ContentLayer, DocItemLabel, DoclingDocument, ProvenanceItem
from docling_core.types.doc.document import Formatting

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cleaner  # noqa: E402


def prov(page):
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 1))


def chunks(doc):
    return [(c.text, c.meta.headings) for c in HierarchicalChunker().chunk(doc)]


def test_empty_formula_gets_its_original_text():
    doc = DoclingDocument(name="t")
    doc.add_formula(text="", orig="RPI = index / 2019")
    assert cleaner.clean(doc)["수식 글 채움"] == 1
    assert any("RPI = index / 2019" in text for text, _ in chunks(doc))


def test_one_off_form_title_comes_back_as_heading_on_its_page_but_repeated_headers_stay_out():
    doc = DoclingDocument(name="t")
    for page in (1, 2):
        doc.add_text(label=DocItemLabel.PAGE_HEADER, text="[별표] 수수료", prov=prov(page), content_layer=ContentLayer.FURNITURE)
    doc.add_text(label=DocItemLabel.TEXT, text="첫 쪽 본문", prov=prov(1))
    form = doc.add_text(label=DocItemLabel.PAGE_HEADER, text="<별지 제1호 서식> 신청서", prov=prov(2),
                        content_layer=ContentLayer.FURNITURE)
    doc.add_text(label=DocItemLabel.TEXT, text="둘째 쪽 본문", prov=prov(2))
    ref = form.self_ref
    assert cleaner.clean(doc)["서식 제목 되살림"] == 1
    assert doc.texts[int(ref.rsplit("/", 1)[1])].label == DocItemLabel.SECTION_HEADER   # 번호는 그대로
    got = chunks(doc)
    assert ("둘째 쪽 본문", ["<별지 제1호 서식> 신청서"]) in got and ("첫 쪽 본문", None) in got
    assert not any("수수료" in text for text, _ in got)   # 쪽마다 반복되는 머리말은 서식 꼴이어도 그대로


def test_bold_paragraphs_stay_plain_text():
    # 굵은 글 → 제목은 해 봤다가 뺐다(계약서에서 정확도가 내려감, cleaner 머리말)
    doc = DoclingDocument(name="t")
    doc.add_text(label=DocItemLabel.TEXT, text="SAMPLE DRAFT", formatting=Formatting(bold=True))
    doc.add_text(label=DocItemLabel.TEXT, text="Body text.")
    cleaner.clean(doc)
    assert ("Body text.", None) in chunks(doc)


def test_math_letters_become_plain_letters_but_other_symbols_stay():
    doc = DoclingDocument(name="t")
    doc.add_formula(text="", orig="𝐼𝐷𝐶 = 𝐼𝐷𝐶𝑟𝑎𝑡𝑒 ∗ 2")
    doc.add_text(label=DocItemLabel.TEXT, text="제①조 x² 10㎡ 𝐑𝐂 ﬁle")
    assert cleaner.clean(doc)["수학 글자 바꿈"] == 2
    assert doc.texts[0].text == "IDC = IDCrate ∗ 2" and doc.texts[0].orig == "𝐼𝐷𝐶 = 𝐼𝐷𝐶𝑟𝑎𝑡𝑒 ∗ 2"
    assert doc.texts[1].text == "제①조 x² 10㎡ RC ﬁle"  # 수학용 글자 칸(U+1D400~1D7FF) 밖은 그대로
