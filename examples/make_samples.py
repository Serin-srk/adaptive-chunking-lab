"""견본 문서 두 개(영어 · 한국어 Word)를 다시 만든다 — 지어낸 내용 · 저작권 걱정 없음(README 의 첫 실행용).
PDF 판(글자층 있는 진짜 PDF · README 결과 화면 그림용)은 같은 내용을 HTML 로 써서 크롬 헤드리스로 인쇄 — 크롬이 없으면 PDF 만 건너뜀.
다시 만들기: uv run python examples/make_samples.py"""
import base64
import html
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.shared import Inches
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")  # shortcut: 맥 크롬 자리만 봄 — 다른 OS 에서 다시 만들 일이 생기면 넓힘
VISITS = [("Q1", 4120), ("Q2", 3880), ("Q3", 5210), ("Q4", 6030)]


def chart() -> bytes:
    """분기별 방문자 막대그림 — 그림 속 글(숫자 · 분기)이 있어서 무료 모드에서도 그림 칸이 비지 않음"""
    img = Image.new("RGB", (640, 360), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(20)
    d.text((20, 12), "Visitors per quarter", fill="black", font=font)
    for i, (q, n) in enumerate(VISITS):
        x, h = 80 + i * 140, n // 25
        d.rectangle([x, 320 - h, x + 80, 320], fill=(70, 110, 180))
        d.text((x + 10, 320 - h - 26), f"{n:,}", fill="black", font=font)
        d.text((x + 25, 328), q, fill="black", font=font)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def build(path: Path, t: dict) -> None:
    doc = Document()
    doc.add_heading(t["title"], 0)
    doc.add_paragraph(t["intro"])
    doc.add_heading(t["h_visits"], 1)
    doc.add_paragraph(t["visits"])
    doc.add_picture(BytesIO(chart()), width=Inches(5))
    doc.add_paragraph(t["caption"])
    doc.add_heading(t["h_budget"], 1)
    doc.add_paragraph(t["budget"])
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, t["cols"]):
        cell.text = text
    for row in t["rows"]:
        for cell, text in zip(table.add_row().cells, row):
            cell.text = text
    doc.add_heading(t["h_rules"], 1)
    for rule in t["rules"]:
        doc.add_paragraph(rule, style="List Number")
    doc.add_heading(t["h_next"], 1)
    for line in t["next"]:
        doc.add_paragraph(line)
    doc.save(path)


EN = {
    "title": "Maple Street Community Library — Annual Report 2026",
    "intro": "Maple Street Community Library is a small neighborhood library run by four staff members and about thirty volunteers. "
             "This report covers visits, spending and the house rules we changed this year. All names and numbers are made up for this example.",
    "h_visits": "1. Visits",
    "visits": "Visits rose in the second half of the year after the reading room reopened in July. "
              "The children's story hour on Saturday mornings was the busiest event, with an average of 46 children per session.",
    "caption": "Figure 1. Visitors per quarter, 2026.",
    "h_budget": "2. Budget",
    "budget": "Total spending was 182,400 dollars, 3 percent under plan. Most of the saving came from energy costs after the roof insulation work.",
    "cols": ["Item", "Planned (USD)", "Spent (USD)"],
    "rows": [["Staff", "120,000", "119,300"], ["Books and media", "38,000", "37,650"], ["Energy", "16,000", "12,450"],
             ["Events", "9,000", "9,800"], ["Repairs", "5,000", "3,200"]],
    "h_rules": "3. House rules changed this year",
    "rules": ["Members may borrow up to 12 items at a time, up from 8.",
              "Late fees for children's books are removed. Adult books keep a fee of 10 cents per day, capped at 5 dollars.",
              "Study rooms can be booked for up to 3 hours a day, at most 7 days ahead."],
    "h_next": "4. Plans for next year",
    "next": ["We plan to open on Sunday afternoons from March, staffed by volunteers.",
             "The local history collection will be scanned so that residents can search it online."],
}
KO = {
    "title": "단풍로 작은도서관 — 2026년 연간 보고서",
    "intro": "단풍로 작은도서관은 직원 네 명과 자원봉사자 서른 명쯤이 꾸려 가는 동네 도서관입니다. "
             "이 보고서는 올해 이용자 수, 쓴 돈, 바꾼 이용 규칙을 정리한 것입니다. 이름과 숫자는 모두 예시로 지어낸 것입니다.",
    "h_visits": "1. 이용자 수",
    "visits": "7월에 열람실을 다시 연 뒤로 하반기 이용자가 늘었습니다. "
              "가장 붐빈 행사는 토요일 오전 어린이 이야기 시간으로, 한 번에 평균 46명이 왔습니다.",
    "caption": "그림 1. 2026년 분기별 이용자 수",
    "h_budget": "2. 예산",
    "budget": "올해 쓴 돈은 모두 1억 8,240만 원으로 계획보다 3% 적었습니다. 지붕 단열 공사 뒤 줄어든 전기·난방비가 대부분입니다.",
    "cols": ["항목", "계획(만 원)", "집행(만 원)"],
    "rows": [["인건비", "12,000", "11,930"], ["도서·자료", "3,800", "3,765"], ["전기·난방", "1,600", "1,245"],
             ["행사", "900", "980"], ["수선", "500", "320"]],
    "h_rules": "3. 올해 바꾼 이용 규칙",
    "rules": ["한 번에 빌릴 수 있는 책을 8권에서 12권으로 늘렸습니다.",
              "어린이 책 연체료를 없앴습니다. 일반 책은 하루 100원, 최대 5,000원까지 그대로 받습니다.",
              "스터디룸은 하루 3시간까지, 7일 앞까지만 예약할 수 있습니다."],
    "h_next": "4. 내년 계획",
    "next": ["3월부터 일요일 오후에도 문을 엽니다. 자원봉사자가 맡습니다.",
             "마을 역사 자료를 스캔해서 주민들이 인터넷으로 찾아볼 수 있게 합니다."],
}

def build_pdf(path: Path, t: dict) -> None:
    """같은 내용을 A4 HTML 로 써서 크롬으로 인쇄 — 제목 · 절 · 그림 · 캡션 · 표 · 번호 목록"""
    e = html.escape
    rows = "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in t["rows"])
    doc = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>body{{font-family:-apple-system,'Apple SD Gothic Neo',sans-serif;"
           f"margin:48px;font-size:12pt;line-height:1.5}}table{{border-collapse:collapse}}td{{border:1px solid #888;padding:4px 10px}}"
           f"tr:first-child td{{font-weight:bold}}</style></head><body><h1>{e(t['title'])}</h1><p>{e(t['intro'])}</p>"
           f"<h2>{e(t['h_visits'])}</h2><p>{e(t['visits'])}</p><img width='420' src='data:image/png;base64,{base64.b64encode(chart()).decode()}'>"
           f"<p><i>{e(t['caption'])}</i></p><h2>{e(t['h_budget'])}</h2><p>{e(t['budget'])}</p><table><tr>"
           + "".join(f"<td>{e(c)}</td>" for c in t["cols"]) + f"</tr>{rows}</table><h2>{e(t['h_rules'])}</h2><ol>"
           + "".join(f"<li>{e(r)}</li>" for r in t["rules"]) + f"</ol><h2>{e(t['h_next'])}</h2>"
           + "".join(f"<p>{e(x)}</p>" for x in t["next"]) + "</body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "doc.html"
        src.write_text(doc, encoding="utf-8")
        subprocess.run([str(CHROME), "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/prof", "--no-pdf-header-footer",
                        f"--print-to-pdf={path}", src.as_uri()], check=True, capture_output=True, timeout=120)


if __name__ == "__main__":
    build(HERE / "library-report.docx", EN)
    build(HERE / "library-report-ko.docx", KO)
    if CHROME.exists():
        build_pdf(HERE / "library-report.pdf", EN)
    print("examples/library-report.docx · library-report-ko.docx · library-report.pdf")
