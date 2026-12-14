"""OCR 언어 자동 판별 — --ocr-lang 을 안 주면 PDF · 그림 파일마다 OCR 언어를 스스로 정한다(무료 · 로컬).

1. 글자층 있는 PDF: 글자층 글자의 문자 체계로(한글 · 가나 · 한자 · 키릴 · 아랍 · 라틴)
2. 라틴 문자: 그 언어의 표시 글자가 라틴 글자의 0.3% 이상이면 그 언어(ãõ 포르투갈어 · äöüß 독일어 · èêàœ 프랑스어 · ñ¿¡áíóú 스페인어 순) · 없으면 영어
3. 스캔 PDF · 그림 파일: 첫 스캔 쪽만 한국어 OCR → 한글이 많으면 한국어, 아니면 스페인어 OCR(악센트까지 읽는 라틴 모델)로 다시 → 1 · 2
못 정하면 None — 파이프라인이 --ocr-lang 을 달라고 멈춘다. 계획 · 문턱: 내부 기록 전에 고정)
"""
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MIN_LETTERS = 50
SCAN_CHARS = 20          # 쪽 글자층이 이보다 적으면 스캔 쪽(scan_read 와 같은 기준)
PROBE_PAGES = 3          # 스캔 쪽을 몇 쪽까지 읽어 볼지(앞 쪽이 빈 쪽일 때)
# (문자 체계, 문턱, 언어) — 위에서부터. 일본어는 한자도 쓰므로 가나를 먼저, 한국어 문서는 영어가 섞여도 한글 10%면 한국어
SCRIPTS = [("KANA", 0.05, "iso:ja"), ("HANGUL", 0.10, "iso:ko"), ("CJK", 0.30, "iso:zh-Hans"),
           ("CYRILLIC", 0.30, "iso:ru"), ("ARABIC", 0.30, "iso:ar"), ("LATIN", 0.30, None)]
# shortcut: 라틴은 넷만 가름 — 이탈리아어 · 폴란드어 등은 대개 영어로 감(영어 모델도 악센트 없는 글자는 읽음), 그런 문서가 들어오면 글자 줄을 더함
# 순서가 중요: 스페인어는 앞 셋의 글자를 안 쓰고, 포르투갈어는 áíóú 도 씀. 비율로 세야 영어 문서 속 사람 · 땅 이름(Rüschlikon 등)에 안 걸림
# 2026-11-28 결과를 본 뒤 고침(처음 규칙은 ñ¿¡ 개수 2개 이상 — 스페인어 스캔 6개 · 영어 4개를 틀림, plan.md 「결과 1」)
LATIN_MARKS = [("iso:pt", "ãõ"), ("iso:de", "äöüß"), ("iso:fr", "èêàœ"), ("iso:es", "ñ¿¡áíóú")]
MIN_RATE = 0.003


def script_of(ch: str) -> str:
    name = unicodedata.name(ch, "")
    return "KANA" if name.startswith(("HIRAGANA", "KATAKANA")) else name.split(" ")[0]


def guess(text: str) -> tuple[str | None, dict]:
    """글 → (OCR 언어 | None, 까닭). 글자(isalpha)만 셈"""
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < MIN_LETTERS:
        return None, {"글자": len(letters), "까닭": f"글자 {MIN_LETTERS}자 미만"}
    count = Counter(script_of(ch) for ch in letters)
    share = {s: round(count[s] / len(letters), 3) for s, _, _ in SCRIPTS if count[s]}
    for script, need, tag in SCRIPTS:
        if share.get(script, 0) >= need:
            if script == "LATIN":
                tag, marks = latin(text)
                return tag, {"글자": len(letters), "문자 몫": share, "라틴 표시 글자": marks}
            return tag, {"글자": len(letters), "문자 몫": share}
    return None, {"글자": len(letters), "문자 몫": share, "까닭": "문턱을 넘는 문자 체계 없음"}


def latin(text: str) -> tuple[str, dict]:
    low = text.lower()
    latin_letters = sum(1 for ch in low if ch.isalpha() and script_of(ch) == "LATIN") or 1
    rate = {tag: round(sum(low.count(c) for c in chars) / latin_letters, 4) for tag, chars in LATIN_MARKS}
    tag = next((t for t, _ in LATIN_MARKS if rate[t] >= MIN_RATE), "iso:en")
    return tag, {k: v for k, v in rate.items() if v}


def layer_pages(path: Path) -> list[str]:
    import pypdfium2
    pdf = pypdfium2.PdfDocument(path)
    try:
        return [page.get_textpage().get_text_range() for page in pdf]
    finally:
        pdf.close()


def one_page(path: Path, index: int, out: Path) -> Path:
    import pypdfium2
    src, new = pypdfium2.PdfDocument(path), pypdfium2.PdfDocument.new()
    try:
        new.import_pages(src, [index])
        new.save(str(out))
    finally:
        new.close()
        src.close()
    return out


def ocr_text(file: Path, lang: str, convert) -> str:
    """OCR 글 — 표는 Markdown 에만, 그림 안 글은 texts 에만 있어 둘 다(겹쳐도 비율은 거의 같음)"""
    doc = convert(file, [lang])[0]
    return doc.export_to_markdown() + " " + " ".join(t.text for t in doc.texts)


def probe(file: Path, convert) -> tuple[str | None, dict]:
    """쪽 하나를 OCR 로 읽어 판별 — 한국어 모델 먼저, 한글이 적으면 스페인어(라틴) 모델로 다시"""
    tag, info = guess(ocr_text(file, "iso:ko", convert))
    if tag == "iso:ko":
        return tag, info | {"읽은 모델": "iso:ko"}
    tag, info = guess(ocr_text(file, "iso:es", convert))
    return tag, info | {"읽은 모델": "iso:ko → iso:es"}


def detect(path: Path, convert) -> tuple[str | None, dict]:
    """파일 → (OCR 언어 | None, 까닭 — meta 의 ocr_lang_auto). convert = convert_docling.convert(같은 변환 설정)"""
    if path.suffix.lower() in IMAGES:
        tag, info = probe(path, convert)
        return tag, {"어디서": "그림 OCR"} | info
    pages = layer_pages(path)
    tag, info = guess("".join(pages))
    if tag:
        return tag, {"어디서": "PDF 글자층"} | info
    scans = [i for i, t in enumerate(pages) if len(t.strip()) < SCAN_CHARS][:PROBE_PAGES]
    with tempfile.TemporaryDirectory(prefix="chunking-lab-lang-") as tmp:
        for i in scans:
            tag, got = probe(one_page(path, i, Path(tmp) / f"p{i + 1}.pdf"), convert)
            if tag:
                return tag, {"어디서": f"스캔 {i + 1}쪽 OCR", "글자층": info} | got
    return None, {"어디서": "못 정함", "글자층": info, "읽어 본 스캔 쪽": [i + 1 for i in scans]}
