"""문장 계열 청킹 방식 4개 — 문장 묶음 · Sliding Window · Sentence Window · Hierarchical+Semantic.

strategies.py 는 건드리지 않는다. 빌더가 여기 함수 두 개(sentence_sized · sentence_unsized)를 등록한다.
입력은 DoclingDocument 본문 글(source_map)뿐 — PDF 전용 코드 없음.
"""

import functools
import re

from source_map import groups, heading_before, is_heading, source_text, text_run
from strategies import INPUT, SEMANTIC_MODEL, always, entry, fixed_cuts, sized

# 문장 끝: 「. ? !」 + 공백, 또는 줄바꿈. 약어(Dr. U.S.)·소수점 뒤 공백에서도 잘린다 — 단순함을 택한 한계(semantic_ko 와 같은 규칙).
SENTENCE_END = r"(?<=[.?!])\s+|\n+"
MIN_SENTENCES = 2  # 문장이 이보다 적은 절은 Semantic 으로 쪼개지 않고 통째로 둔다
WINDOW = 2         # Sentence Window: 앞뒤 문장 수


def sentence_spans(text: str, base: int = 0) -> list[tuple[int, int]]:
    """text 속 문장마다 (시작, 끝) — base 를 더한 위치. 빈 문장은 건너뛴다."""
    out, pos = [], 0
    for m in [*re.finditer(SENTENCE_END, text), None]:
        end = m.start() if m else len(text)
        seg = text[pos:end]
        if seg.strip():
            out.append((base + pos + len(seg) - len(seg.lstrip()), base + pos + len(seg.rstrip())))
        if m:
            pos = m.end()
    return out


# ---------- 크기를 정하는 방식 ----------

def pack_split(tokenizer, size: int):
    """문장을 통째로 size 토큰까지 담는다. 문장 하나가 size 보다 길면 그 문장만으로 청크 하나(자르지 않음)."""
    def split(text: str) -> list[str]:
        out, first, last = [], None, None
        for s, e in sentence_spans(text):
            if first is not None and tokenizer.count_tokens(text[first:e]) > size:
                out.append(text[first:last])
                first = None
            if first is None:
                first = s
            last = e
        return out + ([text[first:last]] if first is not None else [])
    return split


def sliding_split(tokenizer, size: int):
    """토큰 size 개 창을 size//2 칸씩 밀며 자른다(50% 겹침). 글자 위치표로 원문을 그대로 잘라 낸다."""
    cut = fixed_cuts(tokenizer, size, max(1, size // 2))
    return lambda text: [text[s:e] for s, e in cut(text)]


def sentence_sized(tokenizer, size: int) -> dict:
    """크기 size 를 정하는 문장 방식 2개."""
    tok = sized(tokenizer, size)
    tok_name = tok.get_tokenizer().name_or_path
    return {
        "sentence": entry(f"문장 묶음 · {size}", "자체", "문장 묶기",
                          "문장 단위로 나눈 뒤 문장을 통째로 한도까지 담음 (문장 중간은 자르지 않음, 한도보다 긴 문장은 혼자 한 청크)",
                          {"토크나이저": tok_name, "크기(토큰)": size, "문장 끝": "「.?!」 + 공백, 줄바꿈", "겹침": 0, "입력": INPUT},
                          text_run(pack_split(tok, size)), always),
        "sliding": entry(f"Sliding Window · {size}/{size // 2}", "자체", "슬라이딩 윈도우",
                         "토큰 한도만큼의 창을 절반씩 겹치며 밀고 가며 자름 (단어 중간도 자름, 같은 내용이 두 청크에 들어감)",
                         {"토크나이저": tok_name, "크기(토큰)": size, "미는 칸(토큰)": size // 2, "겹침": "50%", "입력": INPUT},
                         text_run(None, fixed_cuts(tok, size, max(1, size // 2))), always),
    }


# ---------- 길이 제한이 없는 방식 ----------

def window_run(doc) -> dict:
    """행 = 문장 하나(검색용), 부모 = 그 문장 + 같은 절 안의 앞뒤 WINDOW 문장(답변용). 절 = 제목~다음 제목."""
    text, spans = source_text(doc)
    rows, parents = [], []
    for g in groups(spans, is_heading):
        sents = sentence_spans(text[g[0][0]:g[-1][1]], g[0][0])
        for k, (s, e) in enumerate(sents):
            lo, hi = sents[max(0, k - WINDOW)][0], sents[min(len(sents) - 1, k + WINDOW)][1]
            rows.append({"text": text[s:e], "context": text[s:e], "headings": heading_before(spans, s),
                         "items": [it for a, b, it in spans if a < e and b > s], "parent": len(parents)})
            parents.append({"text": text[lo:hi], "items": [it for a, b, it in spans if a < hi and b > lo]})
    return {"rows": rows, "parents": parents}


def section_split(spans, split_section):
    """절마다 split_section(글) 로 쪼갠 조각을 이어 붙인다. 조각이 두 절에 걸치지 않는다.
    제목 줄은 그 절 첫 조각에 붙여 제목만 덜렁 남는 청크를 막는다. 문장이 MIN_SENTENCES 보다 적은 절은 통째로."""
    def split(text: str) -> list[str]:
        out = []
        for g in groups(spans, is_heading):
            section = text[g[0][0]:g[-1][1]]
            if len(sentence_spans(section)) < MIN_SENTENCES:
                out.append(section)
                continue
            head = text[g[0][0]:g[0][1]] if is_heading(g[0][2]) else ""
            body = (text[g[1][0]:g[-1][1]] if len(g) > 1 else "") if head else section  # 제목뿐인 절은 몸통 없음
            pieces = split_section(body) if body.strip() else []
            if head:
                pieces = [head + " " + pieces[0], *pieces[1:]] if pieces else [head]
            out += pieces
        return out
    return split


@functools.cache
def semantic_splitter():
    """SemanticChunker(strategies.py 의 semantic_ko 와 같은 임베딩·문장 규칙). 모델은 처음 쓸 때 불러온다."""
    from langchain_experimental.text_splitter import SemanticChunker
    from langchain_huggingface import HuggingFaceEmbeddings

    return SemanticChunker(HuggingFaceEmbeddings(model_name=SEMANTIC_MODEL), sentence_split_regex=SENTENCE_END)


def hier_run(split_section):
    """절로 먼저 나눈 뒤 절 안을 split_section 으로. text_run 이 조각을 원문 요소에 되돌린다."""
    def run(doc):
        return text_run(section_split(source_text(doc)[1], split_section))(doc)
    return run


def lazy_semantic_split(text: str) -> list[str]:
    return semantic_splitter().split_text(text)


def sentence_unsized(tokenizer) -> dict:  # tokenizer: 등록 시그니처를 다른 방식과 맞추려고 받음(이 두 방식은 토큰 한도가 없다)
    """길이 제한이 없는 문장 방식 2개."""
    return {
        "sentence_window": entry(f"Sentence Window · ±{WINDOW}문장", "자체", "문장 창",
                                 f"문장 하나씩 임베딩해 찾고, 찾으면 그 문장과 같은 절의 앞뒤 {WINDOW}문장씩을 답변 모델에 넘김 (제목을 넘지 않음)",
                                 {"검색 단위": "문장 1개", "Parent": f"앞뒤 {WINDOW}문장(같은 절 안)", "문장 끝": "「.?!」 + 공백, 줄바꿈",
                                  "입력": INPUT}, window_run, always),
        "hier_semantic": entry("Hierarchical + Semantic", "자체+LangChain", "절 나누기 + SemanticChunker",
                               "제목~다음 제목으로 절을 먼저 나누고, 절 안에서 뜻이 바뀌는 곳에서 자름 (절을 넘지 않음, 짧은 절은 통째로)",
                               {"1단계": "제목~다음 제목", "2단계": "SemanticChunker", "임베딩 모델": SEMANTIC_MODEL,
                                "자르는 기준": "percentile 95", "문장 끝": "「.?!」 + 공백, 줄바꿈",
                                "통째로 두는 절": f"문장 {MIN_SENTENCES}개 미만", "입력": INPUT},
                               hier_run(lazy_semantic_split), always),
    }
