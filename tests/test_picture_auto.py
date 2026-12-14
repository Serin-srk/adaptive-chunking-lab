import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import picture_auto as pa  # noqa: E402


def test_split_orientation():
    assert pa.split_orientation("ORIENTATION: rotated\nA chart.") == ("A chart.", "rotated")
    assert pa.split_orientation("Orientation: upright\n\nA map.") == ("A map.", "upright")
    assert pa.split_orientation("A photo of a man.") == ("A photo of a man.", None)


def _fake(answers):
    """질문과 그림 크기로 답을 돌려주는 가짜 모델 — 호출을 센다."""
    log = []

    def ask(image, prompt):
        log.append((image.size, prompt == pa.AUTO_PROMPT))
        return answers(image, prompt)
    return ask, log


def test_upright_costs_one_call():
    from PIL import Image
    ask, log = _fake(lambda im, p: "ORIENTATION: upright\nok")
    got = pa.describe_upright(Image.new("RGB", (40, 20)), ask)
    assert got == {"text": "ok", "flag": "upright", "angle": 0, "calls": 1} and len(log) == 1


def test_rotated_checks_four_then_redescribes_straight():
    from PIL import Image
    # 세로로 누운 그림(20×40). 가로(40×20)가 되는 방향만 「똑바름」 — 90° 와 270° 둘 다 가로라 90° 만 예라고 답하게 함
    calls = {"n": 0}

    def answers(im, p):
        if p == pa.AUTO_PROMPT:
            return "ORIENTATION: rotated\nsideways" if im.size == (20, 40) else "ORIENTATION: upright\nstraight"
        calls["n"] += 1
        return "yes" if calls["n"] == 2 else "no"  # 순서 0·90·180·270 중 두 번째(90°)
    ask, log = _fake(answers)
    got = pa.describe_upright(Image.new("RGB", (20, 40)), ask)
    assert got["angle"] == 90 and got["text"] == "straight" and got["calls"] == 6


def test_rotated_but_no_clear_yes_keeps_original():
    from PIL import Image
    ask, _ = _fake(lambda im, p: "ORIENTATION: rotated\nx" if p == pa.AUTO_PROMPT else "no")
    got = pa.describe_upright(Image.new("RGB", (20, 40)), ask)
    assert got["angle"] == 0 and got["text"] == "x" and got["calls"] == 5
