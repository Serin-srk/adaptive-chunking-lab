"""워드 번호 다시 세기 — 스타일로 물려받은 번호도 셈 · 같은 정의끼리 이어 셈 · 다시 시작은 그 단계부터 아래만 · Docling 번호를 바꿈"""
import zipfile

from docling_core.types.doc import DocItemLabel, DoclingDocument

import docx_numbers as dn

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
STYLES = f"""<w:styles {NS}>
<w:style w:styleId="Heading1"><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr></w:style>
<w:style w:styleId="TOCHeading"><w:basedOn w:val="Heading1"/></w:style>
<w:style w:styleId="Heading2"><w:pPr><w:numPr><w:numId w:val="1"/><w:ilvl w:val="1"/></w:numPr></w:pPr></w:style></w:styles>"""
NUMBERING = f"""<w:numbering {NS}><w:abstractNum w:abstractNumId="0">
<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>
<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/><w:lvlText w:val="%1.%2"/></w:lvl>
<w:lvl w:ilvl="2"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="o"/></w:lvl></w:abstractNum>
<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
<w:num w:numId="2"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>
<w:lvlOverride w:ilvl="1"><w:startOverride w:val="1"/></w:lvlOverride></w:num></w:numbering>"""


def para(text, style=None, num=None, lvl=None):
    pr = (f'<w:pStyle w:val="{style}"/>' if style else "") + (f'<w:numPr><w:ilvl w:val="{lvl or 0}"/><w:numId w:val="{num}"/></w:numPr>' if num else "")
    return f"<w:p><w:pPr>{pr}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"


def make(tmp_path, paras):
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{''.join(paras)}</w:body></w:document>")
        z.writestr("word/styles.xml", STYLES)
        z.writestr("word/numbering.xml", NUMBERING)
    return path


def test_numbers_count_like_word(tmp_path):
    path = make(tmp_path, [
        para("Índice", "TOCHeading"),          # 1. — 번호를 스타일 사슬로 물려받음(EDPB)
        para("Preámbulo", "Heading1"),         # 2.
        para("Uno", "Heading2"),               # 2.a
        para("Dos", "Heading2"),               # 2.b
        para("Sub", "Heading2", num=2, lvl=1),  # 다시 시작은 그 단계부터 아래만 → 2.a(위 단계 2 그대로 · Anexo VII)
        para("Tres", "Heading2"),              # 같은 정의 이어 셈 → 2.b
        para("Punto", num=1, lvl=2),           # 글머리표 → 없음
        para("1. Hecho a mano", "Heading1"),   # 3. (번호는 세지만 글에 손으로 친 번호 — fix 가 그대로 둠)
        para("Anexo", num=2),                  # num 2 는 이미 씀 → 다시 시작 안 함 → 4.
    ])
    got = {n: lab for n, (lab, _) in dn.numbers(path).items()}
    assert got == {1: "1.", 2: "2.", 3: "2.a", 4: "2.b", 5: "2.a", 6: "2.b", 8: "3.", 9: "4."}


def test_override_at_top_level_restarts_shared_count(tmp_path):
    path = make(tmp_path, [para("A", "Heading1"), para("B", "Heading1"), para("Annex", num=2), para("Next", "Heading1")])
    assert [lab for lab, _ in dn.numbers(path).values()] == ["1.", "2.", "1.", "2."]  # R10: 다시 시작 뒤 원래 목록도 거기서 이어 셈


def test_fix_replaces_docling_numbers_only(tmp_path, monkeypatch):
    doc = DoclingDocument(name="t")
    head = doc.add_heading(text="1 Preámbulo")
    group = doc.add_list_group()
    item = doc.add_list_item(text="Las cláusulas", marker="1.", enumerated=True, parent=group)
    plain = doc.add_text(label=DocItemLabel.TEXT, text="Sin número")
    typed = doc.add_text(label=DocItemLabel.TEXT, text="3.1 Hecho a mano")
    same = doc.add_heading(text="5 Igual")
    manual = doc.add_list_item(text="7. Manual", marker="", enumerated=False, parent=group)  # 원본 글에 번호를 손으로 침
    want = {1: ("2.", "preámbulo"), 2: ("2.1.", "lascláusulas"), 3: ("4.", "sinnúmero"), 4: ("9.", "3.1hechoamano"), 5: ("5.", "igual"), 6: ("7.", "7.manual")}
    link = {head.self_ref: 1, item.self_ref: 2, plain.self_ref: 3, typed.self_ref: 4, same.self_ref: 5, manual.self_ref: 6}
    monkeypatch.setattr(dn, "numbers", lambda path: want)
    monkeypatch.setattr(dn.docx_map, "safe_link", lambda d, p: {"para": link})
    changes, why = dn.fix(doc, tmp_path / "a.docx")
    assert why is None
    assert (head.text, item.marker, plain.text, typed.text, same.text) == ("2. Preámbulo", "2.1.", "4. Sin número", "3.1 Hecho a mano", "5 Igual")
    assert (manual.marker, manual.enumerated) == ("", False)
    assert [(c["before"], c["after"]) for c in changes] == [("1", "2."), ("1.", "2.1."), ("", "4.")]
