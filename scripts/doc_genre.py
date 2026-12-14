"""문서 종류 알아보기(무료 규칙 · 2026-12-12 · plan 내부 기록) — 논문 · 재무 · 기타.

기록만(profile 의 genre) · 방식 고르기 · 검색엔 아직 안 씀. 확실하지 않으면 「기타」(재정렬을 안 켜는 지금 엔진 그대로).
- 논문: 참고문헌 제목 + ((초록 또는 주제어) + 인용 3개 이상 또는 학술 절 셋 이상 + 인용 10개 이상) · 참고문헌이 안 잡혀도 초록 + 학술 절 셋 이상
- 재무: 재무제표 개념(재무상태표 · 손익 · 현금흐름 · 자본변동 · 주석 · 감사 · 주당이익 · 이익잉여금 · 부채총계 · 포괄손익 · 10-K/Q)이 다섯 가지 이상
  (같은 개념의 여러 말 · 여러 언어는 하나로 셈 — 계약서 · 입찰 서류 · 은행 통계가 재무제표 이름을 몇 개 부르는 것과 가름)
"""
import re
import unicodedata

HEAD = r"(?im)^\s*(?:#+\s*)?(?:\d+[.)]?\s*)?"
ABSTRACT = re.compile(HEAD + r"(?:abstract|초\s*록|要\s*旨|要\s*約|resumen|resumo|zusammenfassung|r[ée]sum[ée]|sommario|riassunto|samenvatting|purpose\s*:)\b")
REFS = re.compile(HEAD + r"(?:references|bibliography|works cited|literature cited|참\s*고\s*문\s*헌|参考文献|引用文献|referencias(?: bibliogr[áa]ficas)?|refer[êe]ncias(?: bibliogr[áa]ficas)?|literatur(?:verzeichnis)?|bibliographie|r[ée]f[ée]rences(?: bibliographiques)?|bibliografia|riferimenti bibliografici)\s*$")
SECTIONS = re.compile(HEAD + r"(introduction|related work|methods?|methodology|materials and methods|experiments?|results|discussion|conclusions?|서\s*론|연구\s*방법|결\s*과|고\s*찰|결\s*론|introducci[óo]n|m[ée]todos?|resultados|conclusi[óo]n(?:es)?|einleitung|ergebnisse|fazit|はじめに|結論|考察)\b")
KEYWORDS = re.compile(r"(?im)^\s*(?:#+\s*)?(?:key\s*words?|index terms|주제어|핵심어|중심\s*단어|색인\s*단어|palabras clave|palavras-chave|schl[üu]sselw[öo]rter|mots[- ]cl[ée]s|キーワード|parole chiave)\b")
CITES = re.compile(r"\bet al\.|\[\d{1,3}(?:[,–-]\s*\d{1,3})*\]|\([A-Z][A-Za-z'-]+(?: (?:and|&) [A-Z][A-Za-z'-]+)?,? (?:19|20)\d\d[a-z]?\)")
FINANCE = {  # 개념 하나 = 여러 말 · 여러 언어 — 서로 다른 개념이 몇 가지 나오나만 셈
    "재무상태표": r"balance sheets?|statements? of financial position|재무상태표|대차대조표|貸借対照表|balance general|estado de situaci[óo]n financiera|balan[çc]o patrimonial|\bbilanz\b",
    "손익": r"income statements?|statements? of (?:consolidated )?(?:operations|income|earnings)|손익계산서|損益計算書|estado de resultados|demonstra[çc][ãa]o do resultado|gewinn- und verlustrechnung|compte de r[ée]sultat",
    "현금흐름": r"statements? of cash flows?|cash flow statements?|현금흐름표|キャッシュ・?フロー計算書|flujos? de efectivo|fluxos? de caixa|kapitalflussrechnung|flux de tr[ée]sorerie",
    "자본변동": r"changes in (?:shareholders'?|stockholders'?)? ?equity|자본변동표|株主資本等?変動計算書|株主資本",
    "주석": r"notes to the (?:consolidated )?financial statements|재무제표에 대한 주석|連結財務諸表注記",
    "감사": r"independent auditor|report of independent registered|감사보고서|監査報告書",
    "주당이익": r"earnings per share|주당\s*(?:순)?이익|1株当たり",
    "이익잉여금": r"retained earnings|이익잉여금|利益剰余金",
    "부채총계": r"total (?:current )?liabilities|부채총계|負債合計",
    "포괄손익": r"comprehensive income|포괄손익|包括利益",
    "연결": r"연결재무제표|consolidated financial statements|連結財務諸表",
    "10-K/Q": r"form 10-[kq]\b",
}
FINANCE_RE = {k: re.compile(p, re.I) for k, p in FINANCE.items()}


def classify(text: str) -> dict:
    """글 → {"genre": 논문|재무|기타, "sure": bool, "why": [걸린 표시]}"""
    text = unicodedata.normalize("NFC", text)
    front = text[: max(8000, len(text) // 10)]
    abstract, refs = bool(ABSTRACT.search(front)), bool(REFS.search(text))
    sections = len({m.group(1).lower().replace(" ", "") for m in SECTIONS.finditer(text)})
    cites = len(CITES.findall(text))
    fin = [k for k, p in FINANCE_RE.items() if p.search(text)]
    keywords = bool(KEYWORDS.search(front))
    why = [f"초록 {abstract}", f"참고문헌 {refs}", f"학술 절 {sections}", f"인용 {cites}", f"주제어 {keywords}", f"재무 개념 {len(fin)}"]
    if len(text) < 1500:
        return {"genre": "기타", "sure": False, "why": why + ["글이 짧음"]}
    if (refs and ((abstract or keywords) and cites >= 3 or sections >= 3 and cites >= 10)) or (abstract and sections >= 3):
        return {"genre": "논문", "sure": refs and abstract and sections >= 2, "why": why}
    if len(fin) >= 5:
        return {"genre": "재무", "sure": len(fin) >= 7, "why": why + fin}
    return {"genre": "기타", "sure": not (refs or abstract or fin), "why": why}


def of_doc(doc) -> dict:
    """DoclingDocument → classify(마크다운 글 · 표 칸 포함)"""
    return classify(doc.export_to_markdown())
