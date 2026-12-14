"""그림 설명(파이프라인용) — 그림마다 Claude Haiku 5.5 high 가 설명을 쓰고, 누운 그림은 세워서 다시 쓴다.
설명은 그 그림 요소의 meta.description 에 넣는다 → Docling 청커는 스스로 넣고, 글 청커는 source_map 이 그림 자리에 넣는다.
요소 번호는 바뀌지 않는다. 결정 2026-11-26(내부 기록 T34~T37).
설명이 없는 그림(작아서 뺌 · 실패 · --pictures none)은 Docling 이 읽어 둔 그림 속 글(캡션 빼고)을 설명 자리에 넣는다(fill_inner_text).
설명이 그림 속 글을 절반도 못 담으면 글로 옮길 때 설명 뒤에 그림 속 글도 붙인다(source_map.picture_text · 2026-12-09).
"""
from concurrent.futures import ThreadPoolExecutor

from docling_core.types.doc.common.meta import DescriptionMetaField
from docling_core.types.doc.items.picture.meta import PictureMeta

from picture_auto import describe_upright
import ai
from source_map import inner_text  # 2026-12-09 source_map 으로 옮김 — repair 는 picture_read.inner_text 로 그대로 부름

AREA = 0.05  # Docling picture_area_threshold 기본값 — 쪽 면적의 5% 미만 그림은 설명하지 않음
CONTEXT_PROMPT = ("Describe this image in a few sentences. It is a picture from a document written in {lang}{caption}. "
                  "Copy any visible text, numbers and labels exactly as written, in their original language. "
                  "Do not guess text you cannot read clearly.")
LANGS = {"iso:ko": "Korean", "iso:en": "English"}
# ↑ 2026-12-13 picture_test 에서 옮김(엔진이 시험 파일을 안 읽게)
SCALE = 3.0  # 시험과 같은 배율(T7 · T34) — 변환의 쪽 그림은 1.5배라 PDF 는 다시 그린다
MIN_SIDE = 64  # 쪽이 없는 형식(워드 · PPT)에서 이보다 작은 그림(아이콘)은 뺌 — 가정, 시험 안 함
INNER_TEXT = "docling 그림 속 글"  # 설명 대신 그림 속 글(무료 · AI 아님)로 채운 그림의 created_by — pipeline 이 AI 글과 가름
ORIENT = ("On the first line write exactly ORIENTATION: upright or ORIENTATION: rotated "
          "(rotated = the content is sideways or upside down). Then, from the next line: ")


def area_share(pic, doc) -> float:
    """그림 상자가 쪽 면적에서 차지하는 몫(Docling 그림 설명이 쓰는 것과 같은 계산)."""
    if not pic.prov:
        return 0.0
    page = doc.pages.get(pic.prov[0].page_no)
    whole = page.size.width * page.size.height if page else 0
    return pic.prov[0].bbox.area() / whole if whole else 0.0


def on_white(img):
    """흰 바탕 위에 얹은 RGB — 그냥 convert("RGB") 는 투명 칸을 검게 남겨 검은 글씨 · 축 이름이 사라짐
    (2026-12-10 · 워드 · PPT 그림 190장 중 46장 · 설명 35개가 「검은 바탕」)"""
    from PIL import Image
    if "A" not in img.getbands() and "transparency" not in img.info:
        return img.convert("RGB")
    rgba = img.convert("RGBA")
    back = Image.new("RGB", rgba.size, "white")
    back.paste(rgba, mask=rgba.getchannel("A"))
    return back


def question(lang: str | None, caption: str) -> str:
    """T34 질문(문서 언어 · 캡션) 앞에 방향 줄 요청을 붙인다. 언어를 모르면 언어 구절을 뺀다"""
    template = CONTEXT_PROMPT if lang else CONTEXT_PROMPT.replace(" written in {lang}", "")
    return ORIENT + template.format(lang=LANGS.get(lang, lang), caption=f' (caption: "{caption}")' if caption else "")


def crops(doc, pdf, only: set[str] | None = None) -> tuple[list[tuple], int, int]:
    """설명할 그림마다 (그림 요소, 자른 그림). PDF 면 쪽을 다시 그려 자르고, 아니면 Docling 그림. 작은 그림 · 이미지 없음 수도 돌려준다.
    only 가 있으면 그 ref 만(그림 종류로 고른 것 · 나머지는 read_pictures 가 「종류로 뺌」으로 셈)"""
    jobs, small, missing, pages = [], 0, 0, {}
    for pic in doc.pictures:
        if only is not None and pic.self_ref not in only:
            continue
        if pdf is not None and pic.prov:
            if area_share(pic, doc) < AREA:
                small += 1
                continue
            pg = pic.prov[0].page_no
            if pg not in pages:
                pages[pg] = pdf[pg - 1].render(scale=SCALE).to_pil()
            b = pic.prov[0].bbox.to_top_left_origin(doc.pages[pg].size.height)
            img = pages[pg].crop(tuple(max(0, v * SCALE) for v in (b.l, b.t, b.r, b.b)))
        else:
            img = pic.get_image(doc)
            if img is None:
                missing += 1
                continue
            if max(img.size) < MIN_SIDE:
                small += 1
                continue
        jobs.append((pic, on_white(img)))
    return jobs, small, missing


def apply(doc, jobs: list[tuple], ask, lang: str | None) -> dict:
    """그림마다 설명을 받아 meta.description 에 넣는다. 한 장이 막혀도 나머지는 계속 — 실패 이유는 돌려줌"""
    errors, n = [], {"설명함": 0, "세움": 0, "실패": 0, "기다림": 0}

    def one(job):
        pic, img = job
        try:
            return pic, describe_upright(img, ask, question(lang, pic.caption_text(doc)))
        except Exception as e:  # 네트워크 · 400 내용 거름 — 그 그림만 설명 없이
            if isinstance(e, ai.Waiting):  # 앱 답 기다림은 실패가 아님(R4 #13)
                return pic, {"waiting": True}
            errors.append(f"{pic.self_ref}: {type(e).__name__} {str(e)[:80]}")
            return pic, None
    with ThreadPoolExecutor(ai.WORKERS) as ex:
        for pic, got in ex.map(one, jobs):
            if (got or {}).get("waiting"):
                n["기다림"] += 1
                continue
            text = (got or {}).get("text", "").strip()
            if not text or text.startswith("(거절"):
                n["실패"] += 1
                if got:
                    errors.append(f"{pic.self_ref}: {text or '빈 답'}")
                continue
            describe(pic, text, ai.label("그림"))
            n["설명함"] += 1
            n["세움"] += bool(got.get("angle"))
    return n | {"오류": errors[:5]}


def describe(pic, text: str, by: str) -> None:
    """그림 설명만 바꿈 — 다른 meta(그림 분류 등)는 그대로(통째로 바꾸면 Docling 모델 · 규칙 분류가 지워졌음, R4b 에서 찾음)"""
    pic.meta = pic.meta or PictureMeta()
    pic.meta.description = DescriptionMetaField(text=text, created_by=by)


def fill_inner_text(doc) -> int:
    """설명이 없는 그림에 그림 속 글을 설명으로 넣는다(돈 안 듦). 설명이 있는 그림은 그대로 — 같은 말이 두 번 들어가지 않게.
    결정 2026-11-26: Haiku 설명이 그림 속 단어의 88% 를 이미 담음(내부 기록)"""
    n = 0
    for pic in doc.pictures:
        if pic.meta and pic.meta.description:
            continue
        if text := inner_text(doc, pic):
            describe(pic, text, INNER_TEXT)
            n += 1
    return n


def read_pictures(doc, path, lang: str | None, only: set[str] | None = None) -> dict:
    """문서의 그림에 설명을 붙인다(그 자리에서 doc 을 고침). 고친 수 · 뺀 수 · 오류를 돌려준다(meta 에 남김)"""
    import pypdfium2
    pdf = pypdfium2.PdfDocument(path) if path.suffix.lower() == ".pdf" else None
    jobs, small, missing = crops(doc, pdf, only)
    out = {"모델": ai.label("그림"), "그림": len(doc.pictures), "작아서 뺌": small, "이미지 없음": missing} | \
          ({"종류로 뺌": len(doc.pictures) - len(only & {p.self_ref for p in doc.pictures})} if only is not None else {})
    if not jobs:
        return out | {"설명함": 0, "세움": 0, "실패": 0, "기다림": 0, "오류": []}
    return out | apply(doc, jobs, ai.asker("그림"), lang)
