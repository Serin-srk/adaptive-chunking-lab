"""그림 설명 + 「누웠을 때만」 바로 세우기 — 그림 1장당 보통 1번만 묻는다.

1) 설명을 받을 때 첫 줄에 방향도 함께 받는다(ORIENTATION: upright / rotated) — 추가 호출 없음
2) 「upright」면 끝. 「rotated」일 때만 네 방향으로 돌려 「똑바른가 예/아니오」(straighten.UPRIGHT_PROMPT) → 고른 방향으로 세워 다시 설명
네 방향 확인만 쓰면 그림마다 4번이라 비효율 — 사용자 지시 2026-11-25 「누웠다고 할 때만 확인」.

실행(Gemini):  uv run python scripts/picture_auto.py <폴더> <모델>   → <폴더>/auto_<모델>.jsonl
실행(Haiku):   uv run python scripts/picture_auto.py <폴더> claude --effort=medium|high   → <폴더>/auto_claude_<effort>.jsonl
실행(Gemma):   ~/Models/.venv-mlx-vlm/bin/python scripts/picture_gemma.py <폴더> --auto   → <폴더>/auto_gemma.jsonl
채점:          uv run python scripts/picture_auto.py score <폴더>   (id 끝 `_r<각도>` 가 정답)
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from straighten import ANSWERS, UPRIGHT_PROMPT, pick, truth  # noqa: E402

AUTO_PROMPT = ("On the first line write exactly ORIENTATION: upright or ORIENTATION: rotated "
               "(rotated = the content is sideways or upside down). Then describe this image in a few sentences.")
AUTO_MAX_TOKENS = 220  # 방향 줄(약 6토큰)을 앞에 붙였으므로 설명 몫 200 을 지키려고 조금 늘림


def split_orientation(text: str) -> tuple[str, str | None]:
    """첫 줄의 ORIENTATION 을 떼어 (설명, 'upright'|'rotated'|None) 으로."""
    first, _, rest = text.strip().partition("\n")
    head = first.lower()
    if "orientation" not in head:
        return text.strip(), None
    flag = "rotated" if "rotated" in head else "upright" if "upright" in head else None
    return rest.strip(), flag


def describe_upright(image, ask, prompt: str = AUTO_PROMPT) -> dict:
    """ask(그림, 질문) → 답 글. 그림은 PIL. 돌아갔다고 할 때만 네 방향을 확인한다. prompt = 첫 줄에 방향을 받는 설명 질문"""
    desc, flag = split_orientation(ask(image, prompt))
    calls = 1
    if flag != "rotated":
        return {"text": desc, "flag": flag, "angle": 0, "calls": calls}
    yes = {k for k in ANSWERS.values() if ask(image.rotate(k, expand=True), UPRIGHT_PROMPT).strip().lower().startswith("yes")}
    calls += 4
    angle = pick(yes)
    if angle:
        desc, _ = split_orientation(ask(image.rotate(angle, expand=True), prompt))
        calls += 1
    return {"text": desc, "flag": flag, "angle": angle, "calls": calls, "yes": sorted(yes)}


def gemini_ask(model: str):
    import io
    from gemini_key import gemini_key
    from ai import GEMINI_CONFIG, gemini_describe
    key = gemini_key()

    def ask(image, prompt: str) -> str:
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        config = {**GEMINI_CONFIG, "maxOutputTokens": AUTO_MAX_TOKENS if prompt == AUTO_PROMPT else 16}
        return gemini_describe(buf.getvalue(), key, model, prompt, config)["text"]
    return ask


def run(folder: Path, ask, name: str) -> Path:
    from PIL import Image
    out = folder / f"auto_{name}.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for cid in json.loads((folder / "sample.json").read_text(encoding="utf-8")):
            start = time.perf_counter()
            got = describe_upright(Image.open(folder / "crops" / f"{cid}.png"), ask)
            fh.write(json.dumps({"id": cid, **got, "sec": round(time.perf_counter() - start, 1)}, ensure_ascii=False) + "\n")
            fh.flush()
    return out


def score(folder: Path) -> dict[str, dict]:
    res = {}
    for path in sorted(folder.glob("auto_*.jsonl")):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        res[path.stem.removeprefix("auto_")] = {
            "그림": len(rows), "방향 맞힘": sum(r["angle"] == truth(r["id"]) for r in rows),
            "똑바른 그림을 돌림": sum(truth(r["id"]) == 0 and r["angle"] != 0 for r in rows),
            "방향 줄 없음": sum(r["flag"] is None for r in rows),
            "평균 호출": round(sum(r["calls"] for r in rows) / max(1, len(rows)), 2),
            "평균 초": round(sum(r["sec"] for r in rows) / max(1, len(rows)), 1)}
    return res


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "score":
        print(json.dumps(score(Path(sys.argv[2])), ensure_ascii=False, indent=1))
    elif sys.argv[2:3] == ["claude"]:  # 생각 토큰이 상한 안에 들어가 Gemini 의 220 대신 그림 설명 시험(T8)과 같은 1024
        from picture_claude import claude_ask
        effort = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--effort=")), "medium")
        print(f"→ {run(Path(sys.argv[1]), claude_ask(effort), f'claude_{effort}')}")
    elif len(sys.argv) == 3:
        print(f"→ {run(Path(sys.argv[1]), gemini_ask(sys.argv[2]), sys.argv[2])}")
    else:
        raise SystemExit(__doc__)
