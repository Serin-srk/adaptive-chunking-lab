"""지금 쓰는 청킹 방식 — 이 파일 한 곳에만 적는다. pipeline.py 가 값을 읽고, export_result.py 가 index.json 의 current 로 화면 맨 위 카드에 넘긴다.
바꿀 때: 내부 기록 에 까닭을 적고 여기만 고친 뒤 `uv run python scripts/export_result.py <결과 폴더>`(index.json 다시 만들기)."""
DEFAULT = "adaptive@v1"    # 기본 처리 모드(Router 정책 · 적응형 · 장부 K18 검증 완료 — 2026-12-02 A7 통과 · 사용자 승인 · policy.py)
FIRST_FALLBACK = "layered@128"  # 1차 Fallback(두 층 · 장부 K3 검증 완료) — 적응형이 안 맞거나 자르다 실패하면
FALLBACK = "fixed@256"     # 최종 Fallback(장부 K1 검증 완료) — 두 층도 안 되거나 다른 방식이 실패하면
OPTION = "mixed@128"       # 원할 때 고르기(--method)
LAYERED = FIRST_FALLBACK  # 두 층(구조 보존) — 2026-12-02 부터 1차 Fallback
PLAIN = "recursive@256"    # Docling 이 못 읽어 글만 뽑았을 때(Fallback ②)
TABLE = "table"            # 숫자 표(CSV · 큰 엑셀)는 자르지 않음 — scripts/tables.py 가 같은 이름을 씀

CURRENT = {  # 화면 맨 위 카드 — 공개판에도 그대로 나가므로 쉬운 설명만(시험 숫자 · 내부 번호는 README 「공개 비교」와 내부 기록 에)
    "decided": "2026-12-02",
    "source": "README — Benchmark / 공개 비교",
    "rows": [
        {"when": "기본", "method": DEFAULT, "label": "적응형",
         "why": "문서를 표 · 목록 · 조항 · 글 같은 덩어리로 나누고 덩어리마다 맞는 방식과 크기로 자름"},
        {"when": "1차 Fallback", "method": FIRST_FALLBACK, "label": "두 층",
         "why": "적응형이 문서에 안 맞거나 자르다 실패하면 — 구조 단위 + 작은 검색 조각"},
        {"when": "최종 Fallback", "method": FALLBACK, "label": "고정 길이 256",
         "why": "두 층도 안 되거나(본문 99% 미만 덮음 등) 다른 방식이 실패하면"},
        {"when": "옵션", "method": OPTION, "label": "섞음 +1",
         "why": "표는 통째로 · 글은 128 토큰 조각 · 찾으면 앞뒤 조각 하나씩", "how": "--method mixed@128"},
        {"when": "글만 있을 때", "method": PLAIN, "label": "Recursive 256",
         "why": "Docling 이 못 읽어 글만 뽑았을 때"},
        {"when": "숫자 표", "method": TABLE, "label": "자르지 않음(pandas)",
         "why": "CSV · 1만 칸 넘는 엑셀은 표 목록만 남기고 질문 때 pandas 로 원본을 엶 · 작은 엑셀은 글 조각 그대로 + 데이터 시트 표 카드"},
    ],
}
