"""스캔 쪽 글 다시 읽기(파이프라인용) — PDF 에서 글자층이 거의 없는 쪽마다 Claude Haiku 5.5 high 에 쪽 그림과
Docling 이 그 쪽에서 찾은 글 칸 목록(번호 · 상자 · 지금 OCR 글)을 한 번에 주고, 칸마다 바른 글을 받아 그 칸의 글만 바꾼다.
요소 수 · 순서 · 번호는 그대로(시험지 정답이 요소 번호). 답이 깨지면(JSON 아님 · 끊김) 칸을 반씩 나눠 다시 묻고(10칸까지),
그래도 깨진 칸 · 내용 거름 · 네트워크 실패는 지금 OCR 그대로.
OCR 이 본 숫자를 AI 가 지웠으면(고친 게 아니면) 칸 끝에 다시 붙인다(keep_numbers · 숫자는 버리지 않음).
결정 2026-11-26(내부 기록 T9~T12 · 내부 기록).
"""
import json
import math
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

from PIL import Image

import ai
from straighten import ANSWERS, UPRIGHT_PROMPT, pick

DPI = 150  # T10~T12 와 같은 해상도
EDGE, TOKENS = 2576, 4784  # Haiku 5.5 가 그림을 줄이지 않고 보는 한도(긴 변 · 그림 토큰 28×28 칸 — Claude 4.7 이후, claude-api 문서 vision-coordinates)
MIN_LETTERS = 20  # 쪽 글자층 글자(기호 · 띄어쓰기 뺌)가 이보다 적으면 스캔 쪽 — 가정
NUM = re.compile(r"\d[\d.,]*\d")
SIMILAR = 0.75  # OCR 숫자와 이만큼 닮은 새 숫자가 그 칸에 있으면 AI 가 고친 것(예: 3,634 → 3,684) — 가정
MIN_SPLIT = 10  # 답이 깨지면 칸을 반씩 나눠 다시 묻는 바닥 — 이 수 이하에서도 깨지면 그 칸들만 OCR 그대로
BATCH = 80  # 한 번에 묻는 칸 수 — 250칸 표 쪽은 나쁜 스캔에서 high 가 생각에 16000 을 다 써 빈 답(2026-11-26 실측) → 나눠 묻기
PROMPT = ("On the first line write exactly ORIENTATION: upright or ORIENTATION: rotated "
          "(rotated = the page content is sideways or upside down). Then, from the next line, output only a JSON object.\n"
          "This is a scanned document page. An OCR engine found the text regions listed below, one per line: id, box "
          "[left, top, right, bottom] in thousandths of the page width and height, then the OCR text, which may have wrong "
          "characters or missing spaces. For every id, give the exact text printed inside that box on the image, as "
          '{"id": "text"}. Boxes can be too small: write the whole paragraph, heading or table cell that each box marks, '
          "even the part outside the box, but never write the same text under two ids. "
          "Keep numbers, dates and spelling exactly as printed; do not translate or reword. "
          "If you cannot read a box, give its OCR text unchanged.\n\n")


def fill(image):
    """그림 파일 쪽 그림 → AI 에 보낼 그림. 한도보다 작으면 한도까지 키우고, 아니면 그대로(API 가 줄임)
    (2026-12-11 · 595 × 841 한국어 스캔에서 작은 글자를 AI 가 지어냄)"""
    w, h = image.size
    f = min(math.sqrt(TOKENS * 28 * 28 / (w * h)), EDGE / max(w, h))
    while f > 1 and (math.ceil(w * f / 28) * math.ceil(h * f / 28) > TOKENS or math.ceil(max(w, h) * f / 28) * 28 > EDGE):
        f *= 0.99
    return image.resize((int(w * f), int(h * f)), Image.LANCZOS) if f > 1 else image


def squash(text: str) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFC", text or ""))


def scan_pages(pdf) -> list[int]:
    """글자층 글자가 MIN_LETTERS 보다 적은 쪽 번호(1부터)"""
    return [i + 1 for i, page in enumerate(pdf) if len(squash(page.get_textpage().get_text_bounded())) < MIN_LETTERS]


def cells(doc, page_no: int) -> list[tuple]:
    """그 쪽의 글 칸 (고칠 것, 상자) — 글이 있는 글 요소 · 표 칸. 고칠 것은 .text 가 있는 Docling 객체"""
    out = [(t, t.prov[0].bbox) for t in doc.texts if t.prov and t.prov[0].page_no == page_no and t.text.strip()]
    for tab in doc.tables:
        if tab.prov and tab.prov[0].page_no == page_no:
            out += [(c, c.bbox) for c in tab.data.table_cells if c.text.strip() and c.bbox]
    return out


def box_pos(doc, page_no: int, box) -> list[int]:
    """상자 → [왼, 위, 오른, 아래] 쪽 너비 · 높이의 천분율(위 왼쪽 기준)"""
    size = doc.pages[page_no].size
    b = box.to_top_left_origin(size.height)
    return [round(v * 1000) for v in (b.l / size.width, b.t / size.height, b.r / size.width, b.b / size.height)]


def listing(doc, page_no: int, items: list[tuple]) -> str:
    rows = []
    for n, (it, box) in enumerate(items, 1):
        pos = box_pos(doc, page_no, box)
        where = f"table row {it.start_row_offset_idx + 1} col {it.start_col_offset_idx + 1}\t" if hasattr(it, "start_row_offset_idx") else ""
        rows.append(f"{n}\t{pos}\t{where}{' '.join(it.text.split())}")
    return "\n".join(rows)


def parse(reply: str) -> tuple[bool, dict]:
    """(누움, {번호: 글}). JSON 이 아니면 ValueError — 빈 답은 생각에 출력 한도를 다 쓴 것"""
    if not (reply or "").strip():
        raise ValueError("빈 답(출력 한도)")
    first, _, rest = (reply or "").strip().partition("\n")
    rotated = "ORIENTATION" in first.upper() and "rotated" in first.lower()
    if "ORIENTATION" not in first.upper():  # 방향 줄을 안 쓰면 똑바른 쪽으로 봄
        rest = reply
    rest = re.sub(r"^\s*```(?:json)?|```\s*$", "", rest.strip()).strip()
    got = json.loads(rest)
    if not isinstance(got, dict):
        raise ValueError("JSON 객체 아님")
    return rotated, {str(k): v for k, v in got.items() if isinstance(v, str)}


def apply(items: list[tuple], got: dict) -> list[tuple]:
    """받은 글로 칸을 바꾼다 → 바꾼 칸마다 (칸, 상자, 전, 후). 빈 답 · 없는 번호는 무시"""
    changes = []
    for n, (it, box) in enumerate(items, 1):
        new = " ".join((got.get(str(n)) or "").split())
        if new and new != it.text:
            changes.append((it, box, it.text, new))
            it.text = new
    return changes


def numbers(text: str) -> dict[str, str]:
    """3자리 이상 숫자 {숫자만: 쓴 모양} — 「1,497,762」는 하나, 「5.5.13,5.5.14」는 둘(쉼표가 천 단위가 아니면 나눔)"""
    out = {}
    for m in NUM.findall(text or ""):
        for part in [m] if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", m) else m.split(","):
            if len(key := re.sub(r"\D", "", part)) >= 3:
                out.setdefault(key, part)
    return out


def keep_numbers(items: list[tuple], changed: list[tuple]) -> int:
    """AI 가 고친 칸에서 OCR 이 본 숫자가 쪽 어디에도 없고, 그 칸의 새 숫자로 고쳐진 것(닮은 숫자)도 아니면 칸 끝에 다시 붙인다.
    Docling 이 숫자를 엉뚱한 칸(긴 문단)에 넣었을 때 AI 가 그 칸을 그림대로 쓰며 숫자를 지움(2026-11-27 스페인어 스캔 부록의 표 칸).
    돌려줌: 되살린 숫자 수 · 바꾼 내용 기록(c)에 kept 와 새 after"""
    if not changed:
        return 0
    have, kept = set(numbers(" ".join(it.text for it, _ in items))), 0
    for it, c in changed:
        new = numbers(c["after"])
        lost = [shape for key, shape in numbers(c["before"]).items()
                if key not in have and not any(SequenceMatcher(None, key, k).ratio() >= SIMILAR for k in new)]
        if lost:
            it.text = c["after"] = f"{it.text} {' '.join(lost)}"
            c["kept"], kept = lost, kept + len(lost)
            have |= set(numbers(" ".join(lost)))
    return kept


_PDFIUM = threading.Lock()  # pypdfium2 는 스레드에 안전하지 않음 — 동시에 그리면 Segmentation fault(2026-11-27 큰 스캔 PDF)


def render(pdf, page_no: int):
    """쪽 그림 — 한 번에 하나만 그림(AI 묻기는 스레드끼리 겹쳐도 됨) · 미리 다 그리지 않음(스캔 수백 쪽이면 메모리가 큼)"""
    with _PDFIUM:
        return pdf[page_no - 1].render(scale=DPI / 72).to_pil().convert("RGB")


def ask_cells(doc, page_no: int, image, part: list, ask, tally: dict) -> list[tuple[list, bool, dict]]:
    """칸 묶음 하나를 묻는다 → [(칸들, 누움, 받은 글)]. 답이 깨지면(끊긴 JSON · 빈 답) 반으로 나눠 다시 묻는다
    (2026-11-27 스페인어 스캔 부록 1 · 5쪽 — 칸 많은 표 쪽에서 답이 중간에 끊김). 내용 거름 · 네트워크 오류는 나누지 않고 위로"""
    try:
        return [(part, *parse(ask(image, PROMPT + listing(doc, page_no, part))))]
    except ValueError:  # json.JSONDecodeError 도 여기
        if len(part) <= MIN_SPLIT:
            tally["못 읽은 칸"] += len(part)
            return [(part, False, {})]
        tally["나눠 물음"] += 1
        half = len(part) // 2
        return ask_cells(doc, page_no, image, part[:half], ask, tally) + ask_cells(doc, page_no, image, part[half:], ask, tally)


def read_page(doc, pdf, page_no: int, ask) -> dict:
    """칸을 BATCH 개씩 나눠 묻는다(같은 쪽 그림). 누웠다는 답은 첫 묶음에서만 봄 — 고치기 전에 멈추려고"""
    items = cells(doc, page_no)
    if not items:
        return {"칸 없음": 1}
    image = render(pdf, page_no)
    out = {"읽은 쪽": 1, "칸": len(items), "바꾼 칸": 0, "숫자 바뀐 칸": 0, "나눠 물음": 0, "못 읽은 칸": 0, "되살린 숫자": 0, "바꾼 내용": []}
    changed, answers = [], []
    for i in range(0, len(items), BATCH):  # 쪽의 답을 다 받은 뒤에 한꺼번에 고침 — 도중에 끊기면 그 쪽은 OCR 그대로(R4 #3)
        answers += ask_cells(doc, page_no, image, items[i:i + BATCH], ask, out)
        if answers[0][1] and i == 0:  # 누운 쪽은 Docling 칸 위치가 엉뚱함 — 고치지 않고 세울 각도만 알아 둠(세워 다시 읽기는 enrich)
            angle = upright_angle(image, ask)
            return {"누운 쪽": 1, "세울 쪽": {page_no: angle} if angle else {}}
    for part, _, got in answers:
        for it, box, before, after in apply(part, got):  # 바꾼 칸은 전 · 후를 다 남김 — 개수만 세면 나중에 맞는지 못 봄(2026-11-27)
            out["바꾼 칸"] += 1
            out["숫자 바뀐 칸"] += re.findall(r"\d", after) != re.findall(r"\d", before)
            out["바꾼 내용"].append(rec := {"page": page_no, "ref": getattr(it, "self_ref", None), "box": box_pos(doc, page_no, box), "before": before, "after": after})
            changed.append((it, rec))
    out["되살린 숫자"] = keep_numbers(items, changed)
    return out


def upright_angle(image, ask) -> int:
    """누운 쪽을 바로 세울 반시계 각도(PIL rotate) — 그림 세우기와 같은 네 방향 예/아니오(T36~T39 · straighten.pick). 못 고르면 0"""
    yes = {k for k in ANSWERS.values() if ask(image.rotate(k, expand=True), UPRIGHT_PROMPT).strip().lower().startswith("yes")}
    return pick(yes)


def upright_copy(path, angles: dict, out) -> None:
    """누운 쪽만 돌린 PDF 사본을 out 에 쓴다(원본은 그대로 — 하우스룰). angles = {쪽: 반시계 각도}. PDF /Rotate 는 시계 방향이라 360 − 각도"""
    import pypdfium2
    pdf = pypdfium2.PdfDocument(path)
    try:
        for page_no, angle in angles.items():
            page = pdf[int(page_no) - 1]
            page.set_rotation((page.get_rotation() + 360 - angle) % 360)
        pdf.save(str(out))
    finally:
        pdf.close()


def read_scans(doc, path, ask=None) -> dict:
    """PDF 의 스캔 쪽 글을 고친다(그 자리에서 doc 을 고침). 센 수 · 오류를 돌려준다(meta 에 남김)"""
    import pypdfium2
    pdf = pypdfium2.PdfDocument(path)
    pages = [p for p in scan_pages(pdf) if p in doc.pages]
    out = {"모델": ai.label("스캔"), "스캔 쪽": len(pages), "읽은 쪽": 0, "칸": 0, "바꾼 칸": 0,
           "숫자 바뀐 칸": 0, "나눠 물음": 0, "못 읽은 칸": 0, "되살린 숫자": 0, "바꾼 내용": [], "누운 쪽": 0, "세울 쪽": {}, "칸 없음": 0, "실패": 0, "기다림": 0, "오류": []}
    if not pages:
        pdf.close()
        return out
    ask = ask or ai.asker("스캔")  # 모델 · effort · 상한은 ai.ROLES 한 곳

    def one(page_no):
        try:
            return read_page(doc, pdf, page_no, ask)
        except Exception as e:  # 400 내용 거름 · 네트워크 · JSON 아님 — 그 쪽만 OCR 그대로
            out["오류"].append(f"{page_no}쪽: {type(e).__name__} {str(e)[:80]}")
            return {"기다림" if isinstance(e, ai.Waiting) else "실패": 1}  # 앱 답 기다림은 실패가 아님(R4 #13)
    try:
        with ThreadPoolExecutor(ai.WORKERS) as ex:
            for done in ex.map(one, pages):
                for k, v in done.items():
                    out[k] = out[k] | v if k == "세울 쪽" else out[k] + v
    finally:
        pdf.close()
    return out | {"오류": out["오류"][:5]}
