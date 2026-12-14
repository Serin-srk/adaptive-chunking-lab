"""읽기 점검표 — 문서를 읽어 들인 뒤(run.json) 이상한 곳을 세어 경고한다. 시험지를 쓰기 전 · 파이프라인 품질 검사용.

실행: uv run python scripts/read_check.py [이름 일부 …]   (없으면 experiments/results 의 문서 전부 — export_result.py 결과)
export_run.py 가 내보낼 때마다 마지막 줄에 자동으로 찍는다.
경고 문턱은 2026-11-26 실측(29문서)으로 정함 — 그날 손으로 찾은 문제 4개(누운 스캔 쪽 · 수식 혼잣말 · 본문이 제목으로 ·
제목 없음)를 모두 잡고, 나머지 문서는 조용하게. Docling 에 의존하지 않는다(run.json 모양만 안다).
"""
import json
import sys
from pathlib import Path

from formula_read import SELF_TALK

EXP = Path(__file__).resolve().parent.parent / "experiments" / "results"
HEADINGS = {"title", "section_header"}
NOT_BODY = {"page_header", "page_footer", "picture", "table", "formula", "caption", "footnote", "document_index"}
LONG_HEADING = 150         # 이보다 긴 제목은 문단으로 봄
LONG_HEADING_SHARE = 0.2   # 제목 중 긴 것이 이 몫 이상 → 본문이 제목으로 읽힘(워드 계약서 63% · 나머지 28문서 1% 이하)
FEW_HEADINGS_BODY = 200    # 본문 요소가 이보다 많은데 제목이 1개 이하 → 제목이 안 잡힘(법령 HTML 1,887 · 긴 계약서 273)
OCR_WEAK = 0.5             # 글의 이 몫 이상이 OCR 인데 AI 가 다시 읽은 쪽이 없음 → 깨진 글 의심(시험 문서 하나는 93%)


def check(run: dict) -> list[str]:
    """경고 목록(없으면 빈 목록). run = run.json 내용"""
    meta, el = run["meta"], run["elements"]
    scans, pics, forms = (meta.get(k) or {} for k in ("scans", "pictures", "formulas"))
    warn = [] if el else ["요소 0개 — 읽은 글이 없음"]
    if scans.get("누운 쪽"):
        warn.append(f"세우지 못한 누운 스캔 쪽 {scans['누운 쪽']}개")
    if scans.get("못 읽은 칸"):  # 나눠 다시 물어도 답이 깨진 칸 — 그 칸만 OCR 그대로(scan_read.ask_cells)
        warn.append(f"스캔 쪽 AI 가 못 읽은 칸 {scans['못 읽은 칸']}개")
    for what, done in (("스캔 쪽", scans), ("수식", forms), ("그림", pics)):
        if done.get("실패"):
            warn.append(f"{what} AI 실패 {done['실패']}개")
    talk = [e["ref"] for e in el if e["label"] == "formula" and SELF_TALK.search(e["text"])]
    if talk:
        warn.append(f"수식에 모델 혼잣말 {len(talk)}개({talk[0]} …)")
    if (meta.get("ocr_share") or 0) >= OCR_WEAK and not scans.get("읽은 쪽"):
        warn.append(f"글의 {meta['ocr_share']:.0%} 가 OCR 인데 AI 가 다시 읽지 않음 — 깨진 글 의심")
    heads = [e["text"] for e in el if e["label"] in HEADINGS]
    body = sum(e["label"] not in NOT_BODY | HEADINGS for e in el)
    long = sum(len(h) > LONG_HEADING for h in heads)
    if heads and long / len(heads) >= LONG_HEADING_SHARE:
        warn.append(f"제목 {len(heads)}개 중 {long}개가 {LONG_HEADING}자 넘음 — 본문이 제목으로 읽힘")
    if body > FEW_HEADINGS_BODY and len(heads) <= 1:
        warn.append(f"본문 요소 {body}개에 제목 {len(heads)}개 — 제목이 안 잡힘")
    return warn


def line(run: dict) -> str:
    """문서 한 줄 요약 — 「읽기 점검 OK」 또는 경고들"""
    warn = check(run)
    return f"읽기 점검 {run['meta']['name'][:50]}: " + ("OK" if not warn else "⚠ " + " · ".join(warn))


def main() -> None:
    only = sys.argv[1:]
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(EXP.glob("*/run.json"))]
    runs = [r for r in runs if not only or any(o in r["meta"]["name"] for o in only)]
    lines = [line(r) for r in runs]
    print("\n".join(lines))
    print(f"— 문서 {len(lines)}개 · 경고 있는 문서 {sum('⚠' in x for x in lines)}개")


if __name__ == "__main__":
    main()
