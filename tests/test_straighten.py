import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import straighten as st  # noqa: E402


def test_parse_orientation_words():
    assert st.parse_orientation("upright") == 0
    assert st.parse_orientation("Rotated right.") == 90
    assert st.parse_orientation("upside-down") == 180
    assert st.parse_orientation("rotated_left") == 270
    assert st.parse_orientation("I am not sure") is None
    assert st.parse_orientation("upside_down, not upright") == 180  # 첫 낱말


def test_truth_from_id():
    assert st.truth("06_004_r270") == 270 and st.truth("04_006") == 0


def test_apply_turns_back_to_upright(tmp_path):
    from PIL import Image
    (tmp_path / "crops").mkdir()
    up = Image.new("RGB", (40, 20), "white")
    up.putpixel((0, 0), (255, 0, 0))  # 왼쪽 위 빨간 점
    up.rotate(-90, expand=True).save(tmp_path / "crops" / "a_r90.png")  # 시계 방향 90°
    (tmp_path / "orient_m.jsonl").write_text(json.dumps({"id": "a_r90", "text": "rotated_right"}) + "\n", encoding="utf-8")
    (tmp_path / "pictures.jsonl").write_text(json.dumps({"id": "a_r90", "doc": "d"}) + "\n", encoding="utf-8")
    (tmp_path / "sample.json").write_text('["a_r90"]', encoding="utf-8")
    back = Image.open(st.apply(tmp_path, "m") / "crops" / "a_r90.png").convert("RGB")
    assert back.size == (40, 20) and back.getpixel((0, 0)) == (255, 0, 0)
    assert st.score(tmp_path)["m"]["맞힘"] == 1


def test_pick_prefers_not_turning():
    assert st.pick({0, 90}) == 0 and st.pick({90}) == 90 and st.pick(set()) == 0 and st.pick({90, 270}) == 0


def test_candidates_and_decide(tmp_path):
    from PIL import Image
    (tmp_path / "crops").mkdir()
    Image.new("RGB", (30, 10)).save(tmp_path / "crops" / "a_r90.png")
    (tmp_path / "sample.json").write_text('["a_r90"]', encoding="utf-8")
    cand = st.make_candidates(tmp_path)
    assert json.loads((cand / "sample.json").read_text()) == ["a_r90_c0", "a_r90_c90", "a_r90_c180", "a_r90_c270"]
    answers = {"a_r90_c0": "no", "a_r90_c90": "Yes.", "a_r90_c180": "no", "a_r90_c270": "no"}
    (cand / "upright_m.jsonl").write_text("".join(json.dumps({"id": i, "text": t}) + "\n" for i, t in answers.items()), encoding="utf-8")
    st.decide(tmp_path)
    assert st.read_angles(tmp_path / "orient_m_check4.jsonl") == {"a_r90": 90}
