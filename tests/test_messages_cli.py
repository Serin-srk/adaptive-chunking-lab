"""명령이 터미널에 쓰는 문장은 문장표(messages.t)로만 — 영어로 고른 사람에게 한국어가 남지 않게(2026-12-13 공개 전 점검)."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import messages  # noqa: E402

# 쓰는 사람이 돌리는 명령과, 그 명령이 부르다 터미널에 쓰는 파일
FILES = ["pipeline", "pipeline_files", "batch", "search", "settings", "export_result", "export_files", "store", "rerank",
         "policy", "plain", "enrich", "cache_trim", "gemini_key", "layout_vote"]
SAY = re.compile(r"\b(print|SystemExit|sys\.exit|ArgumentParser|add_argument)\(")  # 터미널 문장 · 명령 도움말 · sys.exit 도(R4 #19)
KO_LITERAL = re.compile(r"""f?(["'])(?:(?!\1).)*[가-힣](?:(?!\1).)*\1""")


def test_terminal_sentences_go_through_the_message_table():
    bad = []
    for name in FILES:
        for i, line in enumerate((ROOT / "scripts" / f"{name}.py").read_text(encoding="utf-8").splitlines(), 1):
            code = re.sub(r"""\[(["'])[^"']*\1\]""", "[]", line.split("  #")[0])  # 기록 사전 열쇠(why["어디서"])는 문장이 아님
            if SAY.search(code) and KO_LITERAL.search(code):
                bad.append(f"{name}.py:{i}: {line.strip()[:90]}")
    assert bad == []


def test_reading_check_warnings_become_english():
    en = [messages.read_word(w, "en") for w in ["스캔 쪽 AI 가 못 읽은 칸 3개", "그림 AI 실패 2개", "본문 요소 40개에 제목 1개 — 제목이 안 잡힘",
                                                  "글의 35% 가 OCR 인데 AI 가 다시 읽지 않음 — 깨진 글 의심", "일부 쪽만 변환됨 — 3쪽"]]
    assert en == ["3 cells on scanned pages the AI could not read", "2 AI failures (pictures)", "1 headings for 40 body elements — headings were not picked up",
                  "35% of the text is OCR and the AI did not re-read it — it may be garbled", "only some pages were converted — 3쪽"]
    assert messages.read_word("그림 AI 실패 2개", "ko") == "그림 AI 실패 2개"


def test_every_message_has_both_languages_with_the_same_slots():
    for key, (en, ko) in messages.MESSAGES.items():
        assert set(re.findall(r"\{(\w+)", en)) == set(re.findall(r"\{(\w+)", ko)), key


def test_no_function_hides_the_message_function_t():
    """t 를 반복 변수로도 쓰면 그 함수의 멈춤 문장이 UnboundLocalError 로 터짐 — 오류 길에서만 보여 늦게 잡힘(2026-12-13 store.open_store)"""
    import ast
    bad = []
    for path in (ROOT / "scripts").glob("*.py"):
        src, name = path.read_text(encoding="utf-8"), path.stem
        if "from messages import" not in src:
            continue
        tree = ast.parse(src)
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            own, todo = [], list(ast.iter_child_nodes(fn))  # 함수 자신의 이름만 — 내포식(제 칸이 따로)은 안 들어감
            while todo:
                n = todo.pop()
                if not isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Lambda)):
                    own.append(n)
                    todo += ast.iter_child_nodes(n)
            binds = any(isinstance(n, ast.Name) and n.id == "t" and isinstance(n.ctx, ast.Store) for n in own)
            calls = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "t" for n in ast.walk(fn))
            if binds and calls:
                bad.append(f"{name}.py:{fn.lineno} {fn.name}")
    assert bad == []


def test_reasons_on_the_last_line_become_english():
    """끝 줄의 「고른 까닭」 — 직접 고름 · 대체(사슬) · 글만 뽑기(2026-12-13 공개 전 점검)"""
    w = lambda s: messages.word(s, "en")  # noqa: E731
    assert w("사용자가 고름") == "your choice"
    assert w("adaptive@v1 적용 안 됨(본문 글 없음) → layered@128") == "adaptive@v1 doesn't apply (no body text) → layered@128"
    assert w("Docling 변환 실패(Timeout) → 글만 뽑아(PDF 글자층(pypdfium2)) Recursive 256") == \
        "Docling conversion failed (Timeout) → text only (PDF text layer (pypdfium2)) Recursive 256"
    assert w("스캔 3쪽 OCR") == "OCR of scanned page 3" and messages.word("사용자가 고름", "ko") == "사용자가 고름"
