"""Docling 그림 분류 모델(DocumentFigureClassifier-v2.5 · 로컬 · MIT · 33.5MB) 답을 우리 그림 종류로 옮기고 규칙과 합친다(조각 R4b).

모델이 먼저, 규칙(figures.classify)은 보조: 모델 답이 우리 종류로 옮겨지고 확신이 MIN 이상이면 모델 종류를 쓴다.
확신 「높음」 = 모델 확신 SURE 이상(규칙이 「높음」으로 다른 종류를 말하면 낮음) 또는 규칙과 같은 종류. 모델 답이 없거나 약하면 규칙 답 그대로,
우리 종류에 없는 이름(화면 갈무리 · 지도 · 기타 …)을 확신하면 「불확실」(규칙 짐작으로 확정 안 함 — 표본에서 화면 갈무리를 다이어그램 · 표로 짐작했음). 두 답과 근거는 기록에 따로 남김(figures.json 의 classification).
가정: MIN 0.5 · SURE 0.8 은 모델 카드 정확도(0.907)만 보고 정함 — 정답 표본으로 다시 잼(sliceR4b.md).
"""
import os
from pathlib import Path

REPO = "models--docling-project--DocumentFigureClassifier-v2.5"
BY = "DocumentPictureClassifier"  # Docling 이 예측에 붙이는 created_by(2.152 실측)
MIN, SURE = 0.5, 0.8
KIND = {  # 모델 이름(26개) → 우리 종류 · 없는 이름은 규칙에 맡김(모델 이름은 기록에 그대로)
    "line_chart": "차트", "bar_chart": "차트", "pie_chart": "차트", "scatter_plot": "차트", "box_plot": "차트",
    "table": "이미지 표", "flow_chart": "다이어그램", "engineering_drawing": "다이어그램", "chemistry_structure": "다이어그램",
    "photograph": "사진", "logo": "로고", "stamp": "로고", "signature": "로고", "qr_code": "로고", "bar_code": "로고",
    "icon": "장식", "full_page_image": "스캔 이미지", "page_thumbnail": "스캔 이미지",
}  # 규칙에 맡김: screenshot_from_computer · screenshot_from_manual · geographical_map · topographical_map · music · calendar · crossword_puzzle · other


def ready() -> bool:
    """모델 파일이 이 맥에 있나(없으면 Docling 이 변환 때 내려받으려 함 — 그때는 켜지 않음)"""
    hub = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub")
    return (hub / REPO).is_dir()


def answer(pic) -> dict | None:
    """Docling 모델 답(위 3개) — 없으면 None"""
    c = pic.meta.classification if pic.meta and pic.meta.classification else None
    preds = sorted((p for p in (c.predictions if c else []) if p.created_by == BY), key=lambda p: -p.confidence)
    if not preds:
        return None
    top = preds[0]
    return {"label": top.class_name, "confidence": round(top.confidence, 3), "kind": KIND.get(top.class_name),
            "top3": [[p.class_name, round(p.confidence, 3)] for p in preds[:3]], "by": BY}


def combine(model: dict | None, rule: tuple[str, str, list[str]]) -> tuple[str, str, list[str], str]:
    """(종류, 확신, 까닭, 근거) — 근거: 모델 · 모델+규칙 · 모델(규칙과 다름) · 모델(우리 종류 밖 → 불확실) · 규칙(모델 없음 · 약함)"""
    kind, sure, why = rule
    if model is None:
        return kind, sure, why, "규칙(모델 답 없음)"
    if model["confidence"] < MIN:
        return kind, sure, why, f"규칙(모델 확신 {model['confidence']:.2f} < {MIN})"
    said = [f"모델 「{model['label']}」 {model['confidence']:.2f}"]
    if model["kind"] is None:  # 모델이 확신하는 이름이 우리 종류 밖(화면 갈무리 · 지도 …) → 규칙 짐작으로 확정 안 함
        return "불확실", "낮음", said + [f"우리 종류 밖 · 규칙 짐작은 「{kind}」"], "모델(우리 종류 밖)"
    if kind == model["kind"]:
        return kind, "높음", said + why, "모델+규칙"
    high = model["confidence"] >= SURE and sure != "높음"  # 규칙이 「높음」으로 다른 종류를 말하면 낮음
    note = [f"규칙은 「{kind}」({sure})"] if kind != "불확실" else []
    return model["kind"], "높음" if high else "낮음", said + note, "모델(규칙과 다름)" if note else "모델"
