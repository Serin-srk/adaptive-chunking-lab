"""그림 바로 세우기 — 잘라 낸 그림마다 「어느 쪽으로 누웠나」를 모델에게 묻고, 그 답대로 돌려 세운다.

쪽은 똑바른데 그 안의 그림만 누운 경우를 위한 단계(사용자 지시 2026-11-25). 글자 읽기(RapidOCR)로 방향을 재는 방법은
돌린 글자 줄도 잘 읽어 버려 0°·90° 를 못 가려 버림(내부 기록 T4).

1) 방향 묻기:  Gemini  uv run python scripts/straighten.py detect <폴더>   → orient_<모델>.jsonl
              Gemma   ~/Models/.venv-mlx-vlm/bin/python scripts/picture_gemma.py <폴더> --orient   → orient_gemma.jsonl
2) 맞혔나:     uv run python scripts/straighten.py score <폴더>    (그림 id 끝 `_r<각도>` 가 정답, 없으면 0°)
1b) 네 방향 묻기(권장 — 1) 은 왼쪽/오른쪽을 헷갈림): uv run python scripts/straighten.py candidates <폴더>   → <폴더>/candidates/(그림마다 0·90·180·270 반시계로 돌린 4장)
    Gemini  uv run python scripts/straighten.py detect4 <폴더>  · Gemma  picture_gemma.py <폴더>/candidates --upright
    판정    uv run python scripts/straighten.py decide <폴더>   → orient_<모델>_check4.jsonl (「예」라고 한 방향)
3) 세우기:     uv run python scripts/straighten.py apply <폴더> <감지 모델>   → <폴더>/straight_<감지 모델>/ (crops · pictures.jsonl · sample.json · straighten.json)
   그 뒤 picture_gemma.py · picture_test.py gemini · review 를 그 폴더에 그대로 쓴다.
"""
import json
import re
import sys
from pathlib import Path

ORIENT_PROMPT = ("Look at the text and content of this image. How is it currently oriented? Answer with exactly one word: "
                 "upright, rotated_right (the top of the content now points to the right), upside_down, "
                 "or rotated_left (the top of the content now points to the left).")
ORIENT_MAX_TOKENS = 16
ORIENT_CONFIG = {"maxOutputTokens": ORIENT_MAX_TOKENS, "temperature": 0, "thinkingConfig": {"thinkingLevel": "minimal"}}
UPRIGHT_PROMPT = ("Is this image upright, so that its text and content read normally (not rotated sideways or upside down)? "
                  "Answer with exactly one word: yes or no.")
ANSWERS = {"upright": 0, "rotated_right": 90, "upside_down": 180, "rotated_left": 270}  # 지금 시계 방향으로 몇 도 누웠나


def parse_orientation(text: str) -> int | None:
    """모델 답에서 첫 번째 방향 낱말을 찾는다. 못 찾으면 None(→ 돌리지 않음)."""
    found = [(m.start(), ANSWERS[m.group(0)]) for m in re.finditer("|".join(ANSWERS), text.lower().replace(" ", "_").replace("-", "_"))]
    return min(found)[1] if found else None


def truth(cid: str) -> int:
    m = re.search(r"_r(\d+)$", cid)
    return int(m.group(1)) if m else 0


def read_angles(path: Path) -> dict[str, int | None]:
    return {r["id"]: parse_orientation(r["text"]) for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def score(folder: Path) -> dict[str, dict]:
    out = {}
    for path in sorted(folder.glob("orient_*.jsonl")):
        got = read_angles(path)
        ok = sum(a == truth(c) for c, a in got.items())
        wrongly_turned = sum(truth(c) == 0 and a not in (0, None) for c, a in got.items())
        out[path.stem.removeprefix("orient_")] = {"맞힘": ok, "전체": len(got), "답 못 읽음": sum(a is None for a in got.values()),
                                                   "똑바른 그림을 돌림": wrongly_turned}
    return out


def make_candidates(folder: Path) -> Path:
    from PIL import Image
    dest, ids = folder / "candidates", []
    (dest / "crops").mkdir(parents=True, exist_ok=True)
    for cid in json.loads((folder / "sample.json").read_text(encoding="utf-8")):
        image = Image.open(folder / "crops" / f"{cid}.png")
        for k in ANSWERS.values():
            image.rotate(k, expand=True).save(dest / "crops" / f"{cid}_c{k}.png")  # 반시계로 k° — 원래 시계 k° 였다면 이것이 똑바름
            ids.append(f"{cid}_c{k}")
    (dest / "sample.json").write_text(json.dumps(ids), encoding="utf-8")
    return dest


def pick(yes: set[int]) -> int:
    """「예」라고 한 방향 중 고르기: 0° 가 있으면 돌리지 않음(멀쩡한 그림을 돌리는 해가 더 큼), 하나뿐이면 그것, 없거나 여럿이면 돌리지 않음."""
    if 0 in yes or len(yes) != 1:
        return 0
    return next(iter(yes))


def decide(folder: Path) -> list[Path]:
    words = {v: k for k, v in ANSWERS.items()}
    made = []
    for path in sorted((folder / "candidates").glob("upright_*.jsonl")):
        if not path.read_text(encoding="utf-8").strip():  # 돌리다 멈춘 빈 기록은 건너뜀
            continue
        yes: dict[str, set[int]] = {}
        for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
            cid, k = r["id"].rsplit("_c", 1)
            yes.setdefault(cid, set())
            if r["text"].strip().lower().startswith("yes"):
                yes[cid].add(int(k))
        out = folder / f"orient_{path.stem.removeprefix('upright_')}_check4.jsonl"
        out.write_text("".join(json.dumps({"id": c, "text": words[pick(y)], "yes": sorted(y)}) + "\n" for c, y in yes.items()), encoding="utf-8")
        made.append(out)
    return made


def apply(folder: Path, detector: str) -> Path:
    from PIL import Image
    angles = read_angles(folder / f"orient_{detector}.jsonl")
    dest = folder / f"straight_{detector}"
    (dest / "crops").mkdir(parents=True, exist_ok=True)
    for cid, angle in angles.items():
        Image.open(folder / "crops" / f"{cid}.png").rotate(angle or 0, expand=True).save(dest / "crops" / f"{cid}.png")  # 반시계로 되돌림
    src = folder / "pictures.jsonl" if (folder / "pictures.jsonl").exists() else folder / "smolvlm.jsonl"
    rows = [{k: v for k, v in r.items() if k != "smolvlm"} for r in map(json.loads, src.read_text(encoding="utf-8").splitlines())]
    (dest / "pictures.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows if r["id"] in angles), encoding="utf-8")
    (dest / "sample.json").write_text((folder / "sample.json").read_text(encoding="utf-8"), encoding="utf-8")
    (dest / "straighten.json").write_text(json.dumps({"detector": detector, "angles": angles}, ensure_ascii=False, indent=1), encoding="utf-8")
    return dest


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from messages import lab_only
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if cmd == "detect" and len(args) == 1:
        picture_test = lab_only("picture_test")
        picture_test.run_gemini(Path(args[0]), ORIENT_PROMPT, ORIENT_CONFIG, tag="orient")
    elif cmd == "candidates" and len(args) == 1:
        print(f"→ {make_candidates(Path(args[0]))}")
    elif cmd == "detect4" and args:  # detect4 <폴더> [모델 …] — 모델을 안 주면 picture_test.GEMINI_MODELS 전부
        picture_test = lab_only("picture_test")
        picture_test.run_gemini(Path(args[0]) / "candidates", UPRIGHT_PROMPT, ORIENT_CONFIG, tag="upright",
                                models=tuple(args[1:]) or picture_test.GEMINI_MODELS)
    elif cmd == "decide" and len(args) == 1:
        print("\n".join(f"→ {p}" for p in decide(Path(args[0]))))
    elif cmd == "score" and len(args) == 1:
        print(json.dumps(score(Path(args[0])), ensure_ascii=False, indent=1))
    elif cmd == "apply" and len(args) == 2:
        print(f"→ {apply(Path(args[0]), args[1])}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
