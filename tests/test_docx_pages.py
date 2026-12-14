import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import docx_pages as dp  # noqa: E402


class Item:
    def __init__(self, ref, text):
        self.self_ref, self.text = ref, text


def test_found_text_takes_pdf_page_and_unfound_follows_the_one_before():
    pdf = {1: dp.squash("Cover page of the contract for electricity"), 2: dp.squash("Article 1 the parties agree to buy energy every month"),
           3: dp.squash("Article 2 payment is due within thirty days of invoice")}
    items = [Item("#/texts/0", "Contract summary not in pdf at all here"),  # 앞에 찾은 게 없으면 처음 찾은 쪽
             Item("#/texts/1", "Article 1 the parties agree to buy energy"), Item("#/texts/2", "payment"),  # 짧은 글은 3쪽에만 있어도 찾지 않고 앞 쪽
             Item("#/texts/3", "Article 2 payment is due within thirty days")]
    pages, n = dp.borrow(items, pdf)
    assert pages == {"#/texts/0": 2, "#/texts/1": 2, "#/texts/2": 2, "#/texts/3": 3} and n == {"찾음": 2, "앞 쪽을 따름": 2}


def test_text_found_on_two_pages_is_not_trusted():
    pdf = {1: dp.squash("Definitions apply to the whole agreement"), 2: dp.squash("Definitions apply to the whole agreement again"),
           3: dp.squash("Signatures of both parties follow below")}
    items = [Item("#/texts/0", "Signatures of both parties follow"), Item("#/texts/1", "Definitions apply to the whole agreement")]
    assert dp.borrow(items, pdf)[0] == {"#/texts/0": 3, "#/texts/1": 3}


def test_nothing_found_gives_no_pages():
    assert dp.borrow([Item("#/texts/0", "nothing like the pdf text here")], {1: "abc"}) == ({}, {"찾음": 0, "앞 쪽을 따름": 0})
