"""같은 내용 · 같은 판의 DOCX/PDF 원본 고르기(조각 R3) — 파일 이름 · 확장자로 정하지 않고 **글 · 숫자 · 구조 · 판 정보 · 서명**으로 판단.

실행: uv run python scripts/source_pick.py <폴더> [--out <결과.json>]   (판단만 · 아무것도 안 지움 · 무료 · Docling 안 씀)
batch.py 가 처리 전에 부름 — 「같은 내용」 짝은 하나만 처리(중복 처리 · 임베딩 방지) · 고른 쪽 meta 의 source_pick 에 근거 · 원본은 모두 그대로.
- 같은 파일(sha256)은 원래대로 batch 가 건너뜀 — 여기는 내용이 같은데 형식이 다른 짝
- 같은 내용 = 글 5낱말 묶음이 서로 SAME 이상 들어 있고 · 숫자도 SAME 이상 같음 · **한쪽에만 있는 조항 · 조건 · 예외 · 수치 문장이 없음**(유사도만으로 안 정함) · 그림 수 비슷 → DOCX 우선(구조가 좋음 · 쪽 번호는 짝 PDF 에서 빌림),
  단 PDF 에 전자 서명이 있으면 PDF 우선(최종본 · 서명본)
- 표 · 수식은 PDF 쪽을 Docling 없이 셀 수 없어 수만 기록(DOCX 표 · 수식 수) — 차이는 위 문장 · 숫자 비교로 잡음
- 그보다 낮지만 NEAR 이상 = 「다른 판일 수 있음」 · PDF 글자층이 없음(스캔) · 그림 수가 크게 다름 = 「불확실」 → **둘 다 처리**(자동 제외 안 함)
문턱 SAME 0.9 · NEAR 0.6 은 가정(결과 전 고정) — 실측은 내부 기록
"""

import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

SAME, NEAR, SHINGLE, MIN_WORDS = 0.9, 0.6, 5, 30
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def words(text: str) -> list[str]:
    """낱말 · 숫자 덩어리(글자와 숫자는 떼어 냄 — 목차의 「venta49」 같은 붙음)"""
    return re.findall(r"[^\W\d_]+|[0-9]+(?:[.,][0-9]+)*", unicodedata.normalize("NFC", text).lower())  # 숫자는 0-9 만(PDF 글꼴이 깨진 「۲۱۳」 같은 글자는 뺌)


MARK = re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,2})*\.?")  # 자동 번호 모양(1 · 12 · 3.10 · 1.1.9) — 워드는 글자로 저장 안 해 PDF 에만 있음


def content(w: list[str]) -> list[str]:
    """비교용 낱말 — 한 글자 낱말 · 번호 모양 숫자는 뺌(워드 자동 번호 1 · 2 · a · b · 3.1.2)"""
    return [x for x in w if len(x) > 1 and not MARK.fullmatch(x)]


def amounts(w: list[str]) -> Counter:
    """주요 숫자 — 번호 모양이 아닌 3자리 이상(금액 · 날짜 · 수량)"""
    return Counter(x for x in w if x[0].isdigit() and not MARK.fullmatch(x) and sum(c.isdigit() for c in x) >= 3)


def docx_facts(path: Path) -> dict:
    import docx
    d = docx.Document(str(path))
    body = d.element.body
    text = "\n".join("".join(t.text or "" for t in p.iter(f"{W}t")) for p in body.iter(f"{W}p"))
    props = d.core_properties
    return {"text": text, "tables": len(body.findall(f".//{W}tbl")), "images": len(body.findall(f".//{W}drawing")),
            "formulas": len(body.findall(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath")),
            "version": {"modified": props.modified.isoformat() if props.modified else None, "revision": props.revision},
            "signed": False}


def pdf_facts(path: Path) -> dict:
    import pypdfium2
    import pypdfium2.raw as raw
    pdf = pypdfium2.PdfDocument(path)
    try:
        pages = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
        images = body_images([[tuple(o.get_px_size()) for o in pdf[i].get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE])] for i in range(len(pdf))])
        meta = pdf.get_metadata_dict()
    finally:
        pdf.close()
    blob = path.read_bytes()
    return {"text": body_text(pages), "pages": len(pages), "scan_pages": sum(len(t.strip()) < 20 for t in pages), "images": images,
            "version": {"modified": meta.get("ModDate") or None, "producer": meta.get("Producer") or None},
            "signed": b"/ByteRange" in blob and b"/Sig" in blob}  # 전자 서명(서명 사전) — 손 서명 스캔은 못 봄


def body_images(sizes: list[list[tuple]]) -> int:
    """쪽마다 그림 크기(화소) — 여러 쪽에 되풀이되는 것(머리말 로고 등 · 절반 이상 쪽 · 3쪽 이상)은 뺀 그림 수"""
    seen = Counter(x for page in sizes for x in set(page))
    repeat = {x for x, n in seen.items() if n >= max(3, len(sizes) / 2)}
    return sum(1 for page in sizes for x in page if x not in repeat)


def body_text(pages: list[str]) -> str:
    """PDF 글자층에서 워드 본문에 없는 것을 뺌: 여러 쪽에 되풀이되는 머리말 · 꼬리말 줄(숫자는 #로 보고 절반 이상 쪽 · 3쪽 이상) ·
    숫자만 있는 줄(쪽 번호) · 줄 끝 하이픈으로 갈린 낱말은 이음"""
    lines = [[ln.strip() for ln in t.splitlines() if ln.strip()] for t in pages]
    shape = lambda ln: re.sub(r"\d+", "#", ln)  # noqa: E731
    seen = Counter(x for page in lines for x in {shape(ln) for ln in page})
    repeat = {x for x, n in seen.items() if n >= max(3, len(pages) / 2)}
    keep = [ln for page in lines for ln in page if shape(ln) not in repeat and not re.fullmatch(r"[\d\W]+", ln)]
    return re.sub(r"(\w)-\n(\w)", r"\1\2", "\n".join(keep))


def facts(path: Path) -> dict | None:
    """비교 재료 — 못 읽으면 None(짝 판단에서 빠짐 · 처리는 그대로)"""
    try:
        f = docx_facts(path) if path.suffix.lower() == ".docx" else pdf_facts(path)
    except Exception as e:  # 깨진 파일 · 암호 PDF 등 — 판단 안 하고 처리 쪽에 맡김
        return {"error": f"{type(e).__name__}: {str(e)[:80]}"}
    text = f.pop("text")
    raw = words(text)
    w = content(raw)
    f["sentences"] = [(x.strip()[:160], shingles(c)) for x in re.split(r"(?<=[.;:])\s+|\n", text) if len(c := content(words(x))) >= 6]
    f |= {"words": len(w), "shingles": shingles(w),
          "numbers": amounts(raw)}
    return f


def shingles(w: list[str]) -> set:
    return {hash(tuple(w[i:i + SHINGLE])) for i in range(max(0, len(w) - SHINGLE + 1))}


# 한쪽에만 있는 문장이 이것을 담으면 「중요한 차이」(조항 · 조건 · 예외 · 수치) — 여러 언어 낱말 · 12낱말 이상 긴 문장도
KEY = re.compile(r"[0-9]{3,}|art[ií]culo|cl[aá]usula|article|section|clause|anexo|annex|제\s*[0-9]+\s*조|unless|except|provided|subject to|"
                 r"\bif\b|\bnot\b|salvo|excepto|siempre que|sin perjuicio|en caso|supuesto|\bno\b|다만|단서|경우|제외|아니|않", re.IGNORECASE)


def only_in(a: dict, b: dict) -> list[str]:
    """a 에 있고 b 에는 (5낱말 묶음 절반 이상이) 없는 문장 중 중요한 것"""
    return [x for x, sh in a["sentences"] if sh and len(sh & b["shingles"]) / len(sh) < 0.5 and (KEY.search(x) or len(sh) >= 8)]


def overlap(a: set | Counter, b: set | Counter) -> tuple[float, float]:
    """(a 중 b 에 든 몫, b 중 a 에 든 몫)"""
    inter = len(a & b) if isinstance(a, set) else sum((a & b).values())
    na, nb = (len(a), len(b)) if isinstance(a, set) else (sum(a.values()), sum(b.values()))
    return (inter / na if na else 0.0, inter / nb if nb else 0.0)


def compare(d: dict, p: dict) -> dict:
    """DOCX d · PDF p → {relation, keep, why, scores}"""
    text, nums = overlap(d["shingles"], p["shingles"]), overlap(d["numbers"], p["numbers"])
    scores = {"text": [round(x, 3) for x in text], "numbers": [round(x, 3) for x in nums], "words": [d["words"], p["words"]],
              "images": [d["images"], p["images"]], "tables_docx": d["tables"], "formulas_docx": d["formulas"],
              "pdf_scan_pages": p["scan_pages"], "pdf_signed": p["signed"], "version": {"docx": d["version"], "pdf": p["version"]}}
    why = []
    if p["scan_pages"] and p["scan_pages"] >= p["pages"] / 2:
        return {"relation": "불확실", "keep": "둘 다", "why": ["PDF 가 대부분 스캔(글자층 없음) — 글로 비교 못 함"], "scores": scores}
    if min(d["words"], p["words"]) < MIN_WORDS:
        return {"relation": "불확실", "keep": "둘 다", "why": [f"글이 {MIN_WORDS}낱말 미만 — 비교 못 함"], "scores": scores}
    same = min(text) >= SAME and (not d["numbers"] or min(nums) >= SAME)
    key = only_in(d, p), only_in(p, d)
    scores["only"] = {"docx": len(key[0]), "pdf": len(key[1]), "examples": (key[0] + key[1])[:3]}
    if same and (key[0] or key[1]):  # 글이 거의 같아도 한쪽에만 있는 조항 · 조건 · 수치 문장이 있으면 같다고 안 함(2026-11-29 사용자)
        same, why = False, [f"한쪽에만 있는 중요한 문장 DOCX {len(key[0])} · PDF {len(key[1])}"]
    if same and abs(d["images"] - p["images"]) > max(2, d["images"] // 2):
        same, why = False, [f"그림 수가 크게 다름(DOCX {d['images']} · PDF {p['images']})"]
    if same:
        keep = "pdf" if p["signed"] else "docx"
        why = ["글 · 숫자가 서로 " + f"{min(text):.0%} · {min(nums) if d['numbers'] else 1:.0%} 이상 같음"]
        why.append("PDF 전자 서명 있음 → 최종본 · 서명본이라 PDF" if p["signed"] else "같은 판 → 구조 추출이 나은 DOCX(쪽 번호는 PDF 에서 빌림)")
        return {"relation": "같은 내용", "keep": keep, "why": why, "scores": scores}
    if max(text) >= NEAR:
        return {"relation": "다른 판일 수 있음", "keep": "둘 다", "why": why + [f"글 겹침 {min(text):.0%}~{max(text):.0%} — 판이 다르거나 일부만 같음"], "scores": scores}
    return {"relation": "다름", "keep": "둘 다", "why": why, "scores": scores}


def pick(files: list[Path]) -> dict:
    """{"pairs": [짝마다 판단], "skip": {건너뛸 경로: 짝}, "use": {처리할 경로: 짝}} — 짝은 DOCX 하나에 PDF 하나(겹침이 큰 것부터)"""
    docs = {p: facts(p) for p in files if p.suffix.lower() in (".docx", ".pdf")}
    ok = {p: f for p, f in docs.items() if f and "error" not in f}
    cands = []
    for d in (p for p in ok if p.suffix.lower() == ".docx"):
        for q in (p for p in ok if p.suffix.lower() == ".pdf"):
            if max(overlap(ok[d]["shingles"], ok[q]["shingles"])) >= NEAR:
                cands.append((d, q, compare(ok[d], ok[q])))
    cands.sort(key=lambda c: -min(c[2]["scores"]["text"]))
    taken, pairs, skip, use = set(), [], {}, {}
    for d, q, res in cands:
        if d in taken or q in taken:
            continue
        taken |= {d, q}
        pair = {"docx": str(d), "pdf": str(q)} | res
        pairs.append(pair)
        if res["relation"] == "같은 내용":
            keep, drop = (d, q) if res["keep"] == "docx" else (q, d)
            skip[drop], use[keep] = pair, pair
    unread = {str(p): f["error"] for p, f in docs.items() if f and "error" in f}
    return {"pairs": pairs, "skip": skip, "use": use, "unread": unread}


def main() -> None:
    ap = argparse.ArgumentParser(description="같은 내용 DOCX/PDF 원본 고르기(판단만)")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    got = pick(sorted(p for p in a.folder.rglob("*") if p.is_file() and not p.name.startswith((".", "~$"))))
    report = {"pairs": got["pairs"], "unread": got["unread"]}
    if a.out:
        a.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in got["pairs"]:
        print(f"{p['relation']:9} 고름 {p['keep']:4} · 글 {p['scores']['text']} · 숫자 {p['scores']['numbers']} · 그림 {p['scores']['images']} · {Path(p['docx']).name[:34]} ↔ {Path(p['pdf']).name[:34]} · {' / '.join(p['why'])}")
    print(f"— 짝 {len(got['pairs'])} · 같은 내용(하나만 처리) {len(got['skip'])} · 못 읽음 {len(got['unread'])}")


if __name__ == "__main__":
    main()
