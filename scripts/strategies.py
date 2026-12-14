"""비교할 청킹 방식 모음 — 범용 청킹 파이프라인의 「방식 후보」.

방식마다:
- method: 이름·설명·설정값(청커 객체에서 그대로 읽음)
- run(doc) → {"rows": [{"text", "context", "headings", "items"}], "parents"?: [...]}
- applies(doc) → None 이면 적용, 글이면 「적용 안 됨」 이유 (형식·내용에 맞지 않는 방식은 돌리지 않는다)
입력은 언제나 DoclingDocument 또는 그 본문 글(source_map) — PDF 전용 코드를 두지 않는다.
"""

import re

from docling.chunking import HierarchicalChunker, HybridChunker
from docling_core.transforms.chunker.hierarchical_chunker import ChunkingDocSerializer, ChunkingSerializerProvider
from docling_core.transforms.chunker.page_chunker import PageChunker
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from docling_core.transforms.serializer.markdown import MarkdownTableSerializer

import mixed
from source_map import group_rows, groups, heading_before, is_heading, joined_at, source_text, text_run

TRIPLET = "행, 열 = 값 문장(트리플릿)"
INPUT = "Docling 본문 글(제목 #, 표 Markdown)"
SEMANTIC_MODEL = "BAAI/bge-m3"  # 이 맥에 이미 받아져 있음(다른 프로젝트) — 새로 내려받지 않음
CLAUSE = re.compile(r"^\s*(제\s*\d+\s*조|Article\s+\d+|Section\s+\d+)", re.IGNORECASE)
MIN_CLAUSES = 3


class MarkdownTableProvider(ChunkingSerializerProvider):
    """표를 트리플릿 대신 Markdown 표로 — Docling 확장 지점(직렬화기 교체)."""

    def get_serializer(self, doc):
        return ChunkingDocSerializer(doc=doc, table_serializer=MarkdownTableSerializer())


def always(doc):
    return None


def entry(label, source, name, desc, params, run, applies=always) -> dict:
    return {"method": {"name": name, "label": label, "source": source, "desc": desc, "params": params},
            "run": run, "applies": applies}


# ---------- Docling 청커 ----------

def docling_rows(chunker, doc) -> list[dict]:
    return [{"text": c.text, "context": chunker.contextualize(c), "headings": c.meta.headings or [],
             "items": list(c.meta.doc_items)} for c in chunker.chunk(doc)]


def docling_run(chunker):
    return lambda doc: {"rows": docling_rows(chunker, doc)}


def hybrid_params(chunker: HybridChunker, table: str = TRIPLET) -> dict:
    tok = chunker.tokenizer
    return {"토크나이저": tok.get_tokenizer().name_or_path, "토큰 한도": tok.get_max_tokens(),
            "짧은 조각 합치기(merge_peers)": chunker.merge_peers,
            "표 머리줄 반복(repeat_table_header)": chunker.repeat_table_header, "표 글 모양": table}


def has_pages(doc):
    return None if doc.pages else "쪽 정보가 없는 형식(docx·html 등)"


def clause_start(item) -> bool:
    return bool(CLAUSE.match(getattr(item, "text", "") or ""))


def has_clauses(doc):
    n = sum(clause_start(it) for _, _, it in source_text(doc)[1])
    return None if n >= MIN_CLAUSES else f"조항 표시(제N조·Article·Section)가 {n}개뿐 (기준 {MIN_CLAUSES}개)"


def parent_child_run(child: HybridChunker):
    """자식 = Hybrid 작은 청크(검색용), 부모 = 제목에서 다음 제목 전까지의 절(답변 문맥용)."""
    def run(doc):
        text, spans = source_text(doc)
        sections = groups(spans, is_heading)
        owner = {it.self_ref: k for k, g in enumerate(sections) for _, _, it in g}
        rows = docling_rows(child, doc)
        for r in rows:
            r["parent"] = next((owner[it.self_ref] for it in r["items"] if it.self_ref in owner), None)
        parents = [{"text": text[g[0][0]:g[-1][1]], "items": [it for _, _, it in g]} for g in sections]
        return {"rows": rows, "parents": parents}
    return run


def sized(tokenizer: HuggingFaceTokenizer, size: int) -> HuggingFaceTokenizer:
    """같은 토크나이저, 한도만 size — 모든 방식이 같은 잣대를 쓰게 토크나이저 객체 자체를 나눠 쓴다."""
    return HuggingFaceTokenizer(tokenizer=tokenizer.tokenizer, max_tokens=size)


def docling_sized(tokenizer: HuggingFaceTokenizer, size: int) -> dict:
    """크기 size 를 정하는 Docling 방식 4개."""
    tok = sized(tokenizer, size)
    base, no_merge = HybridChunker(tokenizer=tok), HybridChunker(tokenizer=tok, merge_peers=False)
    md = HybridChunker(tokenizer=tok, serializer_provider=MarkdownTableProvider())
    return {
        "hybrid": entry(f"Hybrid · {size}", "Docling", "HybridChunker",
                        "구조대로 자른 뒤 한도에 맞춰 긴 것은 쪼개고 같은 제목의 짧은 것은 합침 (기준)",
                        hybrid_params(base), docling_run(base)),
        "hybrid_no_merge": entry(f"Hybrid · 합치기 끔 · {size}", "Docling", "HybridChunker",
                                 "기준과 같고 짧은 조각을 합치지 않음", hybrid_params(no_merge), docling_run(no_merge)),
        "hybrid_md_table": entry(f"Hybrid · 표 Markdown · {size}", "Docling", "HybridChunker",
                                 "기준과 같고 표를 Markdown 표로 (머리줄 반복이 동작하는지 확인용)",
                                 hybrid_params(md, "Markdown 표"), docling_run(md)),
        "parent_child": entry(f"Parent-Child · {size}/절", "자체+Docling", "HybridChunker + 절 묶기",
                              f"작은 Child(Hybrid·{size})로 찾고, 찾으면 그 Child 가 속한 절(제목~다음 제목) 전체를 Parent 로 돌려줌",
                              {"Child": f"Hybrid · {size}", "Parent": "제목에서 다음 제목 전까지", "Child 토큰 한도": size},
                              parent_child_run(base)),
    }


def docling_unsized() -> dict:
    """길이 제한이 없는 Docling·자체 방식 3개 — 크기와 무관하게 한 번만 돌린다."""
    return {
        "hierarchical": entry("Hierarchical", "Docling", "HierarchicalChunker", "문단·표·목록 하나 = 청크 하나 (길이 제한 없음)",
                              {"토큰 한도": "없음", "표 글 모양": TRIPLET}, docling_run(HierarchicalChunker())),
        "page": entry("쪽 단위", "Docling", "PageChunker", "쪽 하나 = 청크 하나", {"토큰 한도": "없음"},
                      docling_run(PageChunker()), has_pages),
        "clause": entry("조항 단위", "자체", "조항 묶기", "「제N조·Article N·Section N」 줄과 제목에서 새 청크를 시작 (길이 제한 없음)",
                        {"조항 표시": CLAUSE.pattern, "적용 기준": f"조항 표시 {MIN_CLAUSES}개 이상", "입력": INPUT},
                        lambda doc: {"rows": group_rows(doc, lambda it: is_heading(it) or clause_start(it))},
                        has_clauses),
    }


# ---------- 글을 자르는 청커 (LangChain · 고정 길이) ----------

def fixed_cuts(tokenizer: HuggingFaceTokenizer, size: int, stride: int | None = None):
    """토큰 size 개 창의 원문 자리 [(시작, 끝)] — 토크나이저의 글자 위치표 그대로. stride 칸씩 밀고(기본 = size, 겹침 없음),
    창이 끝에 닿으면 멈춘다(뒤에 앞 창에 다 들어가는 조각이 남지 않게)"""
    step = stride or size

    def cut(text: str) -> list[tuple[int, int]]:
        offsets = tokenizer.tokenizer(text, add_special_tokens=False, return_offsets_mapping=True,
                                      verbose=False)["offset_mapping"]
        out = []
        for i in range(0, len(offsets), step):
            out.append((offsets[i][0], offsets[min(i + size, len(offsets)) - 1][1]))
            if i + size >= len(offsets):
                break
        return out
    return cut


def fixed_split(tokenizer: HuggingFaceTokenizer, size: int):
    """토큰 size 개마다 기계적으로 자른다 — 토크나이저의 글자 위치표로 원문을 그대로 잘라 낸다(기준선)."""
    cut = fixed_cuts(tokenizer, size)
    return lambda text: [text[s:e] for s, e in cut(text)]


def mixed_run(split, count):
    """섞음: 표는 통째(크면 행 묶음 · 머리 반복), 표 밖 글은 split, 10토큰 미만 글 조각은 옆 글에 합침 — 자르는 코드는 mixed.py 하나"""
    def run(doc):
        text, spans = source_text(doc)
        tables = [(s, e) for s, e, it in spans if it.label.value in mixed.TABLES]
        rows = []
        for p in mixed.merge_tiny(mixed.mixed_parts(text, tables, split, count), text, count):  # 짧은 조각 합치기(내부 기록 결과 2)
            items = [it for s, e, it in spans if any(a < e and s < b for a, b in p["spans"])]
            start = p["spans"][0][0] if p["spans"] else 0
            rows.append({"text": p["text"], "context": p["text"], "headings": heading_before(spans, start), "items": items, "kind": p["kind"],
                         "at": joined_at(text, p["text"], p["spans"]), "cuts": p["spans"]})
        return {"rows": rows}
    return run


def langchain_sized(tokenizer: HuggingFaceTokenizer, size: int) -> dict:
    """크기 size 를 정하는 글 자르기 방식 2개. Recursive 겹침 = 크기의 1/8 (v1 의 256/32 와 같은 비율)."""
    from recursive_at import RecursiveAt, Split, cuts_of

    overlap, tok_name = size // 8, tokenizer.get_tokenizer().name_or_path
    recursive = RecursiveAt.from_huggingface_tokenizer(tokenizer.tokenizer, chunk_size=size,  # 자리도 정확히(조각 K)
                                                       chunk_overlap=overlap)
    return {
        "fixed": entry(f"고정 길이 · {size}", "자체", "토큰 고정 길이", "토큰 N개마다 기계적으로 자름 (단어 중간도 자름 — 기준선)",
                       {"토크나이저": tok_name, "크기(토큰)": size, "겹침": 0, "입력": INPUT},
                       text_run(None, fixed_cuts(tokenizer, size))),
        "recursive": entry(f"Recursive · {size}/{overlap}", "LangChain", "RecursiveCharacterTextSplitter",
                           "문단 → 줄 → 공백 순으로 경계를 찾아 한도까지 자름, 앞 조각과 조금 겹침",
                           {"토크나이저": tok_name, "크기(토큰)": size, "겹침(토큰)": overlap, "입력": INPUT},
                           text_run(recursive.split_text, cuts_of(recursive))),
        "mixed": entry(f"섞음 · 표 통째 + Recursive {size}/{overlap}", "자체+LangChain", "표 통째 + RecursiveCharacterTextSplitter",
                       "표는 표 하나를 통째로(크면 행 묶음 · 머리 반복), 표 밖 글은 Recursive — 찾으면 앞뒤 한 조각씩 붙여 넘기기를 권함(7~10단계)",
                       {"토크나이저": tok_name, "글 크기(토큰)": size, "겹침(토큰)": overlap, "표 한도(토큰)": mixed.TABLE_SIZE, "입력": INPUT},
                       mixed_run(Split(recursive), tokenizer.count_tokens)),
    }


def sized_table(tokenizer: HuggingFaceTokenizer, size: int) -> dict:
    """크기 size 로 만든 「크기를 정하는 방식」 전부 (키 = 방식 이름, @크기 없음)."""
    from strategies_sentence import sentence_sized  # 갈래 모듈은 이 파일을 불러 쓰므로 여기서 늦게 부른다
    from strategies_table import table_sized
    out = docling_sized(tokenizer, size) | langchain_sized(tokenizer, size) | table_sized(tokenizer, size) | sentence_sized(tokenizer, size)
    for e in out.values():
        e["method"]["size"] = size
    return out


def unsized_table(tokenizer: HuggingFaceTokenizer) -> dict:
    from strategies_sentence import sentence_unsized
    out = docling_unsized() | langchain_unsized() | sentence_unsized(tokenizer)
    for e in out.values():
        e["method"]["size"] = None
    return out


def all_strategies(tokenizer: HuggingFaceTokenizer, sizes: list[int]) -> dict:
    """크기를 정하는 방식은 크기마다 하나씩(키 `이름@크기`, 같은 방식끼리 붙여서), 나머지는 한 번만."""
    per = {n: sized_table(tokenizer, n) for n in sizes}
    return {f"{key}@{n}": per[n][key] for key in per[sizes[0]] for n in sizes} | unsized_table(tokenizer)


def one_strategy(tokenizer: HuggingFaceTokenizer, key: str) -> dict:
    """키 하나(`fixed@256`, `semantic` 등)에 맞는 방식만 만든다 — 파이프라인이 47개를 다 만들지 않게."""
    name, _, size = key.partition("@")
    if name in ("layered", "adaptive"):  # 두 층 · 적응형(A3) 모드 — 실험 내보내기(19종)에는 안 넣고 파이프라인에서만(내부 기록)
        from strategies_layered import layered_entry
        return layered_entry(key)
    table = sized_table(tokenizer, int(size)) if size.isdigit() else unsized_table(tokenizer)
    if name not in table:
        raise KeyError(f"모르는 청킹 방식: {key} (있는 것: {', '.join(sorted(table))})")
    return table[name]


def langchain_unsized() -> dict:
    """길이 제한이 없는 LangChain 방식 3개."""
    from langchain_experimental.text_splitter import SemanticChunker
    from langchain_huggingface import HuggingFaceEmbeddings
    from langchain_text_splitters import MarkdownHeaderTextSplitter

    headers = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "제목")], strip_headers=False)
    embeddings = HuggingFaceEmbeddings(model_name=SEMANTIC_MODEL)
    semantic = SemanticChunker(embeddings)
    semantic_ko = SemanticChunker(embeddings, sentence_split_regex=r"(?<=[.?!])\s+|\n+")

    def semantic_params(s):
        return {"임베딩 모델": SEMANTIC_MODEL, "자르는 기준": f"{s.breakpoint_threshold_type} {s.breakpoint_threshold_amount}",
                "문장 나누기": s.sentence_split_regex, "입력": INPUT}

    return {
        "markdown_header": entry("Markdown 제목 기준", "LangChain", "MarkdownHeaderTextSplitter",
                                 "제목 줄(#)에서만 자름 (길이 제한 없음)", {"자르는 곳": "# 제목 줄", "입력": INPUT},
                                 text_run(lambda t: [d.page_content for d in headers.split_text(t)])),
        "semantic": entry("Semantic · bge-m3", "LangChain", "SemanticChunker",
                          "문장마다 임베딩해 앞뒤 뜻이 크게 바뀌는 곳에서 자름 (길이 제한 없음)",
                          semantic_params(semantic), text_run(semantic.split_text)),
        "semantic_ko": entry("Semantic · 줄바꿈 문장", "LangChain", "SemanticChunker",
                             "Semantic 과 같고 줄바꿈도 문장 끝으로 봄 (마침표 없는 한국어 줄 대응)",
                             semantic_params(semantic_ko), text_run(semantic_ko.split_text)),
    }
