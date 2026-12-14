"""수식 읽기(파이프라인용) — Docling 이 수식이라고 표시한 자리를 PDF 쪽 그림에서 잘라 Claude Haiku 5.5 medium 에게 읽힌다.
규칙은 시험(T26~T32, 내부 기록)에서 정한 그대로: 겹친 상자는 합쳐 한 번(formula_boxes) · 답은 TEXT: / FORMULA: 줄 ·
수식에 [?] 가 있으면 넓혀서, 첫 수식이 = 로 시작하면 왼쪽으로만 넓혀서 한 번만 다시 · 가장자리에 걸린 본문 줄은 버림.
103개 98 맞음 / 4 부분 / 0 틀림(T32). 결정 2026-11-26 사용자 「수식 읽기 이대로 확정하고 파이프라인에 붙이고」.
시험용 코드(그림 저장 · 채점)는 formula_claude.py.
"""
import io
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from formula_boxes import column_left, groups, plan_boxes, to_left, widen
import ai

SCALE = 2.0  # 시험과 같은 배율(pypdfium2 로 다시 그림 — Docling 쪽 그림은 1.5배라 시험 조건과 다름)
MAX_TOKENS = ai.ROLES["수식"]["상한"]  # 값은 ai.ROLES 한 곳 — 실험 스크립트 formula_claude 가 이 이름을 읽음
PROMPT3 = ("This image was cut from a PDF page where a layout model marked a formula. Transcribe everything visible, "
           "in reading order. Reply only with lines that start with TEXT: or FORMULA:. Use TEXT: for ordinary words, "
           "copied exactly in their own language without translating. Use FORMULA: for each formula, in LaTeX without $ "
           "signs; a long formula may continue on the following lines. Read what is in the middle of the image and skip "
           "lines cut off at the top or bottom edge that belong to other formulas. Write only what is visible; where "
           "something is cut off or unreadable write [?] instead of guessing. Add nothing else.")
LABELS = {"TEXT:": "text", "FORMULA:": "formula"}
SELF_TALK = re.compile(r"\b(?:Wait|Hmm|Actually|Oops)\b[,.!]|\bLet me\b|\bI (?:must|need to|should|will) (?:transcribe|re-?read|check|look|write|copy)")
STARTS_WITH_RELATION = re.compile(r"\s*(=|<|>|≤|≥|\\(geq?|leq?|approx|simeq|equiv|sim|propto)\b)")  # 상자가 왼쪽(P_t =)을 놓친 꼴(T32)


def clean_reply(text: str) -> str:
    """```latex 울타리 · $ 를 벗긴다. $ 로 감싼 덩어리가 있으면 그것만(앞뒤 혼잣말은 버림) · 여러 개면 줄로 잇는다"""
    t = text.strip()
    if "```" in t:
        t = t.split("```")[-2] if t.count("```") >= 2 else t.replace("```", "")
        t = t.removeprefix("latex").strip()
    blocks = re.findall(r"\$\$(.+?)\$\$", t, re.S) or re.findall(r"(?<!\$)\$([^$]+)\$(?!\$)", t)
    return "\n".join(b.strip() for b in blocks) if blocks else t


def parse_reply(text: str) -> list[dict]:
    """TEXT: · FORMULA: 줄 → 조각 목록. 첫 꼬리표 앞의 줄(혼잣말)은 버리고, 꼬리표 없는 줄은 앞 조각에 잇는다.
    꼬리표가 하나도 없으면 옛 방식(clean_reply)으로 수식 하나로 본다 — fallback 표시"""
    parts = []
    for line in text.replace("```latex", "").replace("```", "").splitlines():
        s = line.strip().removeprefix("- ")
        label = next((k for k in LABELS if s.startswith(k)), None)
        if label:
            parts.append({"kind": LABELS[label], "text": s[len(label):].strip()})
        elif parts and s:
            parts[-1]["text"] += "\n" + s
    if not parts:
        return [{"kind": "formula", "text": clean_reply(text), "fallback": True}] if text.strip() else []
    for p in parts:
        if p["kind"] == "formula":
            p["text"] = p["text"].strip().strip("$").strip()
    return drop_self_talk([p for p in parts if p["text"]])


def drop_self_talk(parts: list[dict]) -> list[dict]:
    """답 안의 모델 혼잣말(「Wait, I must transcribe …」 — 2026-11-26 Manual de Subastas) 거르기. 혼잣말이 든 조각은 빼고
    (모델이 다음 조각에 고쳐 다시 씀), 그러면 남는 게 없을 때만 그 조각들의 혼잣말 앞까지를 쓴다."""
    clean = [p for p in parts if not SELF_TALK.search(p["text"])]
    if clean or not parts:
        return clean
    cut = [{**p, "text": p["text"][:m.start()].rstrip() if (m := SELF_TALK.search(p["text"])) else p["text"]} for p in parts]
    return [p for p in cut if p["text"]]


def squash(text: str) -> str:
    """비교용 — 소문자 · 글자와 숫자만(한글 포함)"""
    return "".join(c for c in unicodedata.normalize("NFC", text).lower() if c.isalnum())


def drop_known_text(parts: list[dict], page_text: str, least: int = 6) -> list[dict]:
    """자른 그림 가장자리에 걸린 본문 줄 버리기 — TEXT 조각이 그 쪽의 다른 글(수식 아닌 요소)에 이미 있으면 뺀다.
    비교는 글자 · 숫자만([?] · 띄어쓰기 · 문장부호 무시) · 짧은 조각(식 번호 「(1)」 · 「단,」)은 둠. Docling 글이 깨진 문서는 겹칠 글이 없어 다 남는다.
    또 [?] 로 시작하거나 끝나는 TEXT 조각(Haiku 스스로 가장자리에서 잘렸다고 표시한 줄)과 글자가 하나도 없는 조각도 뺀다(T30)"""
    known = squash(page_text)

    def keep(p: dict) -> bool:
        s, k = p["text"].strip(), squash(p["text"])
        if p["kind"] != "text":
            return True
        if not k or s.startswith("[?]") or s.endswith("[?]"):
            return False
        return len(k) < least or k not in known
    return [p for p in parts if keep(p)]


def needs_retry(text: str, tag: str = "v3") -> str:
    """다시 읽을 까닭 — "wide": 수식을 못 읽음([?] · v2 는 답 어디든, v3 는 수식 조각만 — 가장자리 본문 줄로는 안 함, T30)
    "left": 첫 수식이 = 로 시작(상자가 왼쪽을 놓침, T32) · "": 다시 안 읽음"""
    if tag == "v2":
        return "wide" if "[?]" in text else ""
    formulas = [p["text"] for p in parse_reply(text) if p["kind"] == "formula"]
    if any("[?]" in f for f in formulas):
        return "wide"
    return "left" if formulas and STARTS_WITH_RELATION.match(formulas[0]) else ""


HINT = ("\nThe PDF's own text layer for this spot is below. Its layout is flat and it may be garbled; use it only to check "
        "the spelling of names, letters and digits you see in the image, never to add anything not in the image:\n<<<{}>>>")
RUNAWAY = re.compile(r"(.{1,20}?)\1{5,}", re.S)  # 같은 토막이 6번 넘게 이어짐(T40 Gemma \dots 수천 개 · Paddle 吕吕吕)
RELATION_ONLY = re.compile(r"\s*(=|<|>|≤|≥|\\(geq?|leq?|approx|sim)\b)\s*")


DOLLAR = re.compile(r"(?<!\\)\$")  # 수식 조각 안의 $(\$ 는 둠) — 점검 답이 `$\times$` 를 넣어 수식이 깨짐(T44 p89_0)


def brace_debt(text: str) -> tuple[int, bool]:
    """닫히지 않은 { 수 · 중간에 } 가 먼저 나온 적 있나 — \\{ \\} 는 표시용 기호라 뺌"""
    depth, broke = 0, False
    for c in re.sub(r"\\[{}]", "", text):
        depth += (c == "{") - (c == "}")
        broke |= depth < 0
    return depth, broke


def repair(text: str) -> str:
    """수식 조각 고치기(T45) — 안쪽 $ 벗김 · 닫는 } 가 끝에 하나만 모자라면 붙임(붙일 자리가 하나뿐). 괄호 ( ) 는 안 건드림"""
    text = DOLLAR.sub("", text)
    depth, broke = brace_debt(text)
    return text + "}" if depth == 1 and not broke else text


def latex_problems(parts: list[dict]) -> int:
    """repair 로도 못 고치는 문법 문제 수(T45) — 중괄호 짝 · 괄호 짝. 점검 답이 첫 답보다 나빠졌는지 견주는 데 씀"""
    bad = 0
    for p in (p for p in parts if p["kind"] == "formula"):
        text = repair(p["text"])
        depth, broke = brace_debt(text)
        bad += abs(depth) + broke + abs(text.count("(") - text.count(")"))
    return bad


def tidy(parts: list[dict], page_text: str, share: float = 0.6) -> list[dict]:
    """답 다듬기(T41 · 시험용, 파이프라인엔 아직 안 붙음) — ① 되풀이 폭주는 3번으로 ② 「=」만 있는 TEXT 는 다음 수식 앞에 붙임
    (drop_known_text 가 글자 없는 조각이라 버려 맨 앞 = 가 빠짐) ③ TEXT 조각의 낱말(3글자+) 가운데 share 이상이 쪽 글에 있으면
    가장자리 본문 줄로 보고 뺌 — 오타 섞인 줄(「chosing」)도 잡게. 쪽 글에 없는 상자 속 문장(T28 Definition)은 남음
    ④ 수식 조각 안의 $ 는 벗김 ⑤ 닫는 } 가 끝에 하나만 모자라면 붙임(T45)"""
    known, out, carry = squash(page_text), [], ""
    for p in parts:
        text = RUNAWAY.sub(r"\1\1\1", p["text"])
        if p["kind"] == "text" and RELATION_ONLY.fullmatch(text):
            carry += text.strip() + " "
            continue
        if p["kind"] == "formula":
            text, carry = repair(carry + text), ""  # ④ ⑤ (T45)
        else:
            words = [squash(w) for w in re.sub(r"\\[a-zA-Z]+", " ", text).split()]
            words = [w for w in words if len(w) >= 3]
            cut_in = not text.strip()[:1].isupper()  # 가장자리에서 잘려 든 줄은 낱말 중간 · 소문자 · 기호로 시작(T44: 「Image width…」 상자 속 줄을 뺐음)
            if cut_in and known and len(words) >= 4 and sum(w in known for w in words) / len(words) >= share:  # 짧은 이름표는 둠
                continue
        out.append({**p, "text": text})
    return out


def render(parts: list[dict]) -> str:
    """청크에 넣을 글 — 글은 그대로, 수식은 $…$ 로 감싸 읽는 순서대로"""
    return "\n".join(p["text"] if p["kind"] == "text" else f"${p['text']}$" for p in parts)


def cut(img, box: tuple):
    return img.crop(tuple(max(0, v * SCALE) for v in box))


def page_text(doc, pg: int) -> str:
    return " ".join(t.text for t in doc.texts if t.prov and t.prov[0].page_no == pg and t.label != "formula")


def page_jobs(doc, pg: int) -> list[dict]:
    """한 쪽의 수식마다 자를 자리 — box(None = 같은 무리의 대표 root 가 합친 자리를 읽음) · 다시 읽을 자리 wide · left"""
    h = doc.pages[pg].size.height

    def box_of(t) -> tuple:
        b = t.prov[0].bbox.to_top_left_origin(h)
        return (b.l, b.t, b.r, b.b)
    on = [t for t in doc.texts if t.label == "formula" and t.prov and t.prov[0].page_no == pg]
    boxes = [box_of(t) for t in on]
    if not boxes:
        return []
    plan, root = plan_boxes(boxes), groups(boxes)
    texts = [box_of(t) for t in doc.texts if t.prov and t.prov[0].page_no == pg and t.label != "formula"]
    jobs = []
    for i, (t, box) in enumerate(zip(on, plan)):
        others = [o for k, o in enumerate(boxes) if root[k] != i]  # 다른 무리의 날것 상자
        jobs.append({"item": t, "index": i, "root": root[i], "box": box,
                     "wide": box and widen(box, others), "left": box and to_left(box, column_left(box, texts))})
    return jobs


def png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def read_job(crops: dict, known: str, key: str) -> dict:
    """자른 그림 셋(box · wide · left) → 청크에 넣을 글. 다시 읽은 답이 비면(끊김 등) 첫 답을 쓴다"""
    got = ai.call("수식", crops["box"], PROMPT3, key)
    if why := needs_retry(got["text"]):
        again = ai.call("수식", crops[why], PROMPT3, key)
        got = {**again, "retried": why} if again["text"].strip() else got
    return {"text": render(drop_known_text(parse_reply(got["text"]), known)), "retried": got.get("retried", ""), "stop": got["stop"]}


def apply_readings(jobs: list[dict], answers: dict) -> dict:
    """읽은 글을 수식 요소에 넣는다. answers = {(쪽, index): 글 | None(실패)}. 실패 · 빈 답은 Docling 글을 그대로 둔다.
    합쳐 읽힌 상자(box None)는 대표가 읽혔을 때만 비운다 — 같은 수식이 청크에 두 번 들어가지 않게"""
    n = {"읽음": 0, "합쳐 읽음": 0, "실패": 0, "바꾼 내용": []}
    for j in jobs:
        before = j["item"].text
        if j["box"] is None:
            if answers.get((j["page"], j["root"])):
                j["item"].text, n["합쳐 읽음"] = "", n["합쳐 읽음"] + 1
        elif got := answers.get((j["page"], j["index"])):
            j["item"].text, n["읽음"] = got, n["읽음"] + 1
        else:
            n["실패"] += 1
        if j["item"].text != before:  # 전 · 후를 남김(2026-11-27 — 개수만 세면 나중에 맞는지 못 봄)
            n["바꾼 내용"].append({"page": j["page"], "ref": getattr(j["item"], "self_ref", None), "before": before, "after": j["item"].text})
    return n


def read_formulas(doc, pdf, key: str) -> dict:
    """PDF 의 수식 요소 글을 그 자리에서 Haiku 가 읽은 글로 바꾼다. 고친 개수 · 실패 이유를 돌려준다(meta 에 남김)"""
    import pypdfium2
    pages = sorted({t.prov[0].page_no for t in doc.texts if t.label == "formula" and t.prov})
    jobs, work, source = [], {}, pypdfium2.PdfDocument(pdf)
    for pg in pages:
        img, known = source[pg - 1].render(scale=SCALE).to_pil(), page_text(doc, pg)
        for j in page_jobs(doc, pg):
            jobs.append(j | {"page": pg})
            if j["box"]:
                work[(pg, j["index"])] = ({k: png(cut(img, j[k])) for k in ("box", "wide", "left")}, known)
    errors, waiting = [], []

    def one(k):
        try:
            return k, read_job(*work[k], key)
        except Exception as e:  # 한 수식이 막혀도(400 내용 거름 · 네트워크) 나머지는 읽는다 — 실패는 meta 에 남김
            if isinstance(e, ai.Waiting):  # 앱 답 기다림은 실패가 아님(R4 #13)
                waiting.append(k)
                return k, None
            errors.append(f"{k[0]}쪽 {k[1]}: {type(e).__name__} {str(e)[:80]}")
            return k, None
    with ThreadPoolExecutor(ai.WORKERS) as ex:
        got = dict(ex.map(one, list(work)))
    answers = {k: g and g["text"] for k, g in got.items()}
    errors += [f"{k[0]}쪽 {k[1]}: 빈 답({g['stop']})" for k, g in got.items() if g and not g["text"]]
    done = apply_readings(jobs, answers)
    done["실패"], done["기다림"] = done["실패"] - len(waiting), len(waiting)
    return {"모델": ai.label("수식"), "수식": len(jobs), **done,
            "다시 읽음": sum(1 for g in got.values() if g and g["retried"]), "오류": errors[:5]}
