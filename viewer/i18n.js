// 화면 언어(2026-12-13 공개판) — 결과 index.json 의 lang(export_result 가 설정 파일에서 적음)이 en 이면 화면 글자를 영어로 바꿔 끼운다.
// 화면 코드 · 결과 기록은 한국어 그대로 두고, 그려진 글 마디 · title · aria-label · placeholder 를 사전(EN) · 틀(EN_RE)로만 바꾼다.
// 글 전체가 맞을 때만 바꾸고, 안 맞으면 「 · 」 로 나눈 조각마다 다시 본다 — 문서 본문(사전에 없는 글)은 그대로 남는다.
// 새 화면 문장을 넣으면 여기에 영어 짝을 한 줄 더한다(없으면 그 글만 한국어로 보임).
const HG = /[가-힣]/;
const SKIP = ".el-line, .chunk-heading, .chunk-preview, .ask-q, pre, td, th, code";  // 문서 본문 · 질문 글 자리
const ATTRS = ["title", "aria-label", "placeholder", "data-tag"];  // data-tag = 원본 위 상자 이름표(CSS 가 그림)
const KIND = { 본문: "Text", 제목: "Heading", 표: "Table", 조항: "Clause", 그림: "Figure", 수식: "Formula", 목록: "List", 복합: "Mixed" };
const EN = {
  ...KIND,
  결과: "Result", "실험 청킹": "Experiment", "문서 ▾": "Document ▾", 청크: "Chunks", 글: "Text", 문단: "Paragraph", 각주: "Footnote", 캡션: "Caption",
  "문서 목록 열기 — 폴더별로 고르거나 이름으로 찾기 (Esc 로 닫기)": "Open the document list — pick by folder or search by name (Esc to close)",
  "문서 찾기 — 이름·폴더 일부 (Enter: 맨 위 열기)": "Find a document — part of a name or folder (Enter: open the top one)", "문서 찾기": "Find a document",
  "지금 쓰는 청킹 방식": "Chunking method in use", "지금 쓰는 기본 방식": "Default method", "이 문서 한눈에": "This document at a glance",
  "청크 목록 (위·아래 화살표로 이동)": "Chunk list (move with the up/down arrows)", "원본 쪽": "Source page", "이전 쪽": "Previous page", "다음 쪽": "Next page",
  "내용 종류 색": "Content-kind colors", "고른 청크": "Selected chunk", "다른 청크": "Other chunk", "청크 밖 요소": "Outside any chunk", "제목(메타로만)": "Heading (metadata only)",
  "청크 상세": "Chunk detail", "검색 시험": "Search test", "품질 점검": "Quality check", "처리 세부 정보": "Processing details", "질문에 넘긴 조각": "Pieces sent for a question",
  "글 보기": "Text view", 넘김: "sent", "청크 밖": "Outside chunks", 빠짐: "Missing", "청크가 없습니다.": "No chunks.", "표가 없습니다.": "No tables.", "맞는 문서가 없습니다.": "No matching document.",
  // 맨 위 카드
  적응형: "Adaptive", "두 층": "Two layers", "고정 길이 256": "Fixed 256", "1차 Fallback 두 층": "1st fallback: two layers", "최종 Fallback 고정 길이 256": "final fallback: fixed 256",
  "옵션 섞음 +1": "option: mixed +1", "글만 있을 때 Recursive 256": "plain text only: Recursive 256", "숫자 표 자르지 않음(pandas)": "number tables: not cut (pandas)",
  "지금 쓰는 방식을 못 읽음": "Couldn't read the method in use",
  "지금 쓰는 방식 기록이 없습니다 — uv run python scripts/export_result.py <결과 폴더> 로 다시 만드세요": "No record of the method in use — rebuild it with uv run python scripts/export_result.py <result folder>",
  // 형식 · 언어
  워드: "Word", 엑셀: "Excel", 파워포인트: "PowerPoint", "웹 페이지": "Web page", 마크다운: "Markdown", "글 파일": "Text file", 스캔: "Scan",
  "그림(PNG)": "Image (PNG)", "그림(JPG)": "Image (JPG)", "그림(TIFF)": "Image (TIFF)", 영어: "English", 한국어: "Korean", 스페인어: "Spanish", 일본어: "Japanese",
  중국어: "Chinese", 프랑스어: "French", 독일어: "German", 모름: "unknown",
  // 맨 위 요약
  "개로 나눴습니다.": " chunks.", "개를 찾아 자르지 않고 「표 카드」로 남겼습니다.": " tables and kept them whole as “table cards”.",
  "기본(적응형)": "default (adaptive)", "검색 시험 안 함(시험지 없음)": "No search test (no question sheet)", "품질 점검 안 함(표 목록)": "No quality check (table list)",
  "품질 점검 — 실패 · 경고 없음": "Quality check — no failures or warnings", "품질 점검 — 경고 · 확인 못 한 항목": "Quality check — warnings · items not checked",
  "AI 안 씀": "AI not used", "AI 씀": "AI used", "AI: 안 씀(무료)": "AI: not used (free)", "이 파일은 표 단위로 찾습니다(자르지 않음)": "This file is searched table by table (not cut)",
  "적응형 — 본문 · 표 · 조항처럼 내용에 맞춰 나눕니다": "Adaptive — splits by content: text, tables, clauses", "두 층 — 구조 묶음 + 128토큰 검색 조각": "Two layers — structure units + 128-token search pieces",
  "고정 256 — 256토큰씩 일정하게": "Fixed 256 — even 256-token pieces", "표 목록 — 자르지 않고 표 카드 + 판다스 조회": "Table list — not cut; table cards + pandas lookup",
  "적응형 — 본문 · 표 · 조항처럼 내용 종류마다 다른 규칙": "Adaptive — a different rule per content kind (text, tables, clauses)", "두 층 — 구조 단위 + 검색 조각": "Two layers — structure units + search pieces",
  // 청크 상세
  "시험 중": "On trial", "검증 완료": "Verified", 후보: "On trial", "시험 중인 규칙": "Rule on trial", "검증된 규칙": "Verified rule",
  "적응형 전체로는 확인됐지만 이 규칙만 따로는 아직 확인 전": "Checked as part of adaptive, not yet on its own", "따로 시험해 손해가 없음을 확인한 규칙": "Tested on its own and shown to do no harm",
  "원본 어디에 있나": "Where it is in the source", "검색에 쓰는 글": "Text used for search", "기술 정보": "Technical details", "구조 묶음": "Structure unit", "검색 조각": "Search piece",
  "원본 요소": "Source elements", "원본 위치": "Source location", 위치: "Location", 원본: "Source", "청크 글": "Chunk text", "임베딩에 들어가는 글 (제목 + 글)": "Text that goes into the embedding (heading + text)",
  "크기 제한 없음": "no size limit", "단위 통째": "whole unit", "제목 사다리": "heading path", "제목 없는 자리": "no heading", "(글 없음)": "(no text)", 기타: "Other",
  // index.html 의 이름표 · 설명(숨긴 옛 탭 것도 — 화면 읽기 프로그램 · 마우스 올림)
  "문서 목록": "Document list", 화면: "View", 요약: "Summary", "청킹 방식": "Chunking method", "목표 토큰 크기 고르기": "Choose the target token size",
  "비교할 청킹 방식": "Chunking method to compare", 검색: "Search", 성적: "Scores", 평가: "Evaluation",
  "두 방식을 같은 쪽에 나란히 — 한쪽에서 고른 청크와 같은 원본을 쓰는 다른 쪽 청크를 함께 강조": "Two methods side by side on the same page — a chunk picked on one side highlights the chunks on the other side that use the same source",
  "모델별 시험 결과 — 그림 설명 · 스캔 글자 읽기의 정확도 · 시간 · 비용": "Test results by model — accuracy, time and cost of picture descriptions and scan reading",
  "문서 전체 평가 — 검색 · 답변 · 판정 · 청킹 모양": "Evaluation over all documents — search, answers, verdict, chunk shape",
  "시험지 질문마다 뽑힌 청크 — 정답을 찾았나": "Chunks picked for each test question — was the answer found",
  "옛 실험 — 같은 문서를 여러 청킹 방식으로 잘라 나란히 비교": "Old experiment — the same document cut by several chunking methods, side by side",
  "청킹 방식 순위 — 정확도 · 질문당 토큰": "Chunking method ranking — accuracy and tokens per question",
  "파이프라인이 실제로 처리한 결과 — 한눈에 · 원본 위 청크 · 자세히": "What the pipeline actually produced — at a glance, chunks on the source, details", 해당: "applies",
  "같은 절의 문단을 256토큰까지 한 묶음으로 모으고, 검색용으로는 128토큰 안팎으로 나눴습니다(문장이 길면 묶음 그대로).": "Grouped paragraphs of the same section up to 256 tokens and split them into pieces of about 128 tokens for search (kept whole when sentences are long).",
  "표 하나를 한 묶음으로 두고, 512토큰 이하면 통째로, 넘으면 몇 행씩 나누면서 조각마다 머리 행 · 표 제목을 다시 붙였습니다.": "Kept each table as one unit: whole if 512 tokens or less, otherwise split into row groups with the header row and table title repeated on every piece.",
  "조(제n조) 하나를 한 묶음으로 두고, 검색용으로는 항(① ②) 경계에서 256토큰 이하로 나누며 조 제목을 다시 붙였습니다.": "Kept each article as one unit and split it for search at paragraph marks (① ②) into pieces of 256 tokens or less, repeating the article title.",
  "목록 항목 중간에서 끊지 않고, 항목 경계에서 256토큰 묶음 · 128토큰 조각으로 나눴습니다.": "Never cut inside a list item: split at item boundaries into 256-token units and 128-token pieces.",
  "조항 안에 표 · 그림 · 수식이 섞인 부분 — 1024토큰 이하면 한 묶음으로 두고, 안쪽은 종류마다 제 규칙대로 잘랐습니다.": "Clause parts that mix tables, figures or formulas: one unit if 1,024 tokens or less, each kind inside cut by its own rule.",
  "제목은 바로 아래 문단 묶음 앞에 붙이고, 64토큰이 넘는 긴 제목만 따로 두었습니다.": "Headings are attached to the paragraph group right below; only headings over 64 tokens stand alone.",
  "그림 설명과 캡션을 갈라 놓지 않고 한 조각에 넣었습니다(384토큰이 넘으면 256토큰씩).": "Kept the figure description and its caption in one piece (256-token pieces above 384 tokens).",
  "수식을 앞 문단 · 뒤 설명과 함께 384토큰까지 한 조각에 넣었습니다.": "Put the formula with the paragraph before and the explanation after into one piece of up to 384 tokens.",
  "자른 뒤 검사에서 문제가 나와, 이 묶음만 한 단계 작게 다시 잘랐습니다.": "The check after cutting found a problem, so only this unit was cut again one size smaller.",
  "다시 잘라도 검사를 못 넘겨, 이 묶음만 256토큰씩 일정하게 잘랐습니다.": "It still failed the check after re-cutting, so only this unit was cut into even 256-token pieces.",
  "문서 전체를 한 규칙으로 잘랐습니다.": "The whole document was cut with one rule.",
  "표를 자르지 않고, 표마다 시트 · 열 이름 · 단위 · 행 이름을 적은 「표 카드」 하나를 만들었습니다. 질문이 이 카드를 찾으면 원본 표를 판다스로 열어 맞는 칸을 셀 주소와 함께 넘깁니다.": "Tables are not cut: each gets one “table card” listing its sheet, column names, units and row names. When a question finds the card, the source table is opened with pandas and the matching cells are sent with their addresses.",
  // 검색 시험
  "질문을 누르면 넘긴 조각이 목록 · 원본에 「넘김」으로 표시됩니다.": "Click a question to mark the pieces sent for it in the list and on the source (“sent”).",
  맞음: "Hit", 놓침: "Missed", 정답: "Answer", "정답 근거": "Answer evidence", "근거 든 묶음": "Units with the evidence", "넘긴 글": "Text sent",
  "넘긴 묶음 — 누르면 그 청크로": "Units sent — click to open that chunk", "넘긴 묶음에 없음": "Not in the units sent", "여러 곳": "several places", "판정 불가": "Can't judge",
  "시험지가 없는 문서입니다.": "This document has no question sheet.",
  "이 문서는 시험지가 없어 정확도를 알 수 없습니다 — 정확도는 시험지(질문 + 정답 근거)가 있는 문서만 측정합니다.": "Accuracy is unknown: only documents with a question sheet (questions + answer evidence) are measured.",
  // 품질 점검
  "문서 하나를 자른 뒤 무료로 대 본 10항목 — 문제가 있는 항목부터": "10 free checks run after cutting the document — problems first",
  "파싱 누락": "Parsing loss", "청킹 누락": "Chunk loss", 중복: "Overlap", 구조: "Structure", 메타: "Metadata", "검색용 글 잘림": "Embedding cut-off", "임베딩 잘림": "Embedding cut-off",
  "두 층 관계": "Two-layer links", "대체 방식": "Fallback", 값: "Value", 통과: "Pass", 경고: "Warning", 실패: "Fail", "확인 불가": "Can't check", "해당 없음": "N/A",
  "위치 없음": "No location", "원본 위치 없음": "No source location", "본문으로 이동": "Go to the main text", 차트: "Chart", 개체: "Object", 머리말: "Header", 꼬리말: "Footer",
  "쪽 머리말": "Page header", "쪽 꼬리말": "Page footer", "각주는 대조 안 함(미검증)": "Footnotes not compared (unverified)", "확인 못 한 항목": "Items not checked",
  "다른 칸에 섞임": "Mixed into another cell", "칸이 갈림": "Cell split", "크기 넘음": "Over size", 넘침: "Overflow", "빠진 자리": "Missing at", "빠진 숫자": "Missing numbers",
  "점검 기록이 없습니다 — 자르지 않은 표 목록은 청크 점검 10항목을 하지 않습니다.": "No check record — table lists are not cut, so the 10 chunk checks don't apply.",
  "원본 글 대조 없음(글자층 없는 형식)": "No source-text comparison (format has no text layer)", "글자층 없는 쪽은 대조하지 못함(확인 불가로 셈)": "Pages without a text layer can't be compared (counted as can't check)",
  // 처리 세부 정보
  "내용 종류별 청크 수": "Chunks per content kind", "처리 단계 — 단계마다 본 것과 고른 것": "Processing steps — what each step saw and chose",
  "내용 종류마다 쓴 규칙": "Rule used for each content kind", "검색은 어떻게 하나 — 리트리버": "How search works — the retriever", "정확도 자세히 — 세 방식 비교": "Accuracy in detail — three methods compared",
  파일: "Files", "파일 · 버전": "Files · versions", 버전: "Version", 모델: "Model", 넓히기: "Widening", 규칙: "Rule", "크기(토큰)": "Size (tokens)", "본 것": "Saw", "고른 것": "Chose",
  읽기: "Reading", 파싱: "Parsing", "문서 판별": "Document check", "방식 고르기": "Choosing the method", "내용 종류 나누기": "Content kinds", "자른 뒤 검사": "Check after cutting",
  "다시 자르기": "Re-cutting", "검색 준비": "Search setup", "표 판정": "Table check", "표 찾기": "Finding tables", "청킹 방식 고르기": "Choosing the chunking method",
  "결과 폴더": "Result folder", "OCR 안 씀(글자 그대로)": "No OCR (text as is)", 확실: "confident", 불확실: "unsure", "layout_class 규칙(무료)": "layout_class rules (free)", "layout_class 규칙(AI 못 부름)": "layout_class rules (AI could not be called)",
  줄글: "running text", 조항식: "clause-style", "표 위주": "table-heavy", 슬라이드: "slides", "분류 안 함": "not classified", 디시젼: "decision", "셋 중 둘 투표(규칙": "2-of-3 vote (rules",
  "조항식 문서 — 조항 규칙(K12)을 씀": "Clause-style document — uses the clause rule (K12)", "조항식 아님 — 조항 규칙(K12) 안 씀": "Not clause-style — clause rule (K12) not used",
  "문서 종류로 방식을 바꾸는 규칙은 꺼 둠(분류 검증 부족) — 레이아웃은 조항 여부 판단에만 씀": "Rules that change the method by document type are off (classification not verified enough) — layout only decides clauses",
  "조항처럼 내용 종류마다 다른 규칙": "a different rule per content kind, such as clauses", "검증 완료 기본값": "verified default", "대체 없음": "no fallback", "정책 기본": "policy default",
  "조항처럼 내용 종류마다 다른 규칙 — 검증 완료 기본값 (정책 기본)": "a different rule per content kind — verified default (policy default)",
  "OCR 언어": "OCR language", "스캔 페이지 AI 읽기": "AI reading of scanned pages", "수식 AI 다시 읽기": "AI re-reading of formulas", "그림 설명": "Picture descriptions", "바로 세우기": "Rotating upright",
  "Docling 결과 정리": "Cleaning up Docling output", "고친 것 없음": "nothing changed", "파싱 문제 자리 복구": "Repairing parsing problems", "그림 종류 나누기": "Picture types",
  "웹 페이지 메뉴 · 머리글 걸러내기": "Removing web page chrome", "용어 없는 정의 목록 바꾸기": "Fixing definition lists without terms", "원본 짝 고르기": "Picking one of a DOCX/PDF pair",
  "짝 PDF 에서 쪽 번호 빌려 오기": "Pages borrowed from the paired PDF", "읽기 안 함": "not read", "설명 안 함": "not described", "읽기 점검 경고": "Reading-check warnings", "블록 검사 기록 없음": "No block check record",
  "고르기 — ✓ 이 형식에 해당하는 단계": "choosing — ✓ step applies to this format", "읽기 · 고르기 — ✓ 이 형식에 해당하는 단계 · – 해당 없음": "Reading · choosing — ✓ step applies to this format · – N/A",
  "판정 규칙(figures.py)": "Rule-based (figures.py)", "설명 + 캡션 통째": "description + caption kept whole", "그림 속 글로 채움": "filled from text in the picture",
  "내용 종류마다 쓴 규칙 · 크기(토큰)": "Rule used for each content kind · size (tokens)", "내용 종류별 규칙 없음 — 이 방식은 문서를 한 규칙으로 자름": "No per-kind rules — this method cuts the whole document with one rule",
  "검증 완료 = 따로 측정해 확인": "Verified = measured on its own", "시험 중 = 아직 따로 확인 안 함": "On trial = not yet measured on its own", "크기 숫자는 따로 측정한 값이 아니라 가정": "size numbers are assumptions, not measured",
  "크기 숫자(128 · 256 · 384 …)는 따로 측정한 값이 아니라 가정": "Size numbers (128 · 256 · 384 …) are assumptions, not measured",
  "벡터를 만들 때 청크 앞에 문서 제목과 가까운 소제목을 붙임(넘기는 글은 그대로)": "The document title and nearest heading go in front of each chunk when its vector is made (the text sent is unchanged)",
  "질문을 청크와 같은 임베딩 모델로 벡터로 바꿈": "The question is turned into a vector with the same embedding model as the chunks",
  "질문을 표 카드와 같은 임베딩 모델로 벡터로 바꿈": "The question is turned into a vector with the same embedding model as the table cards",
  "안 함(청킹만 — batch 가 벡터를 만듦)": "none yet (chunking only — batch makes the vectors)", "없음(청킹만)": "none (chunking only)",
  "모든 조각과 코사인 유사도 — 가까운 순서대로": "Cosine similarity with every piece — closest first", "찾은 조각마다 넘길 글을 넓힘(아래 「넓히기」)": "Each piece found is widened before sending (see “Widening” below)",
  "넓히지 않음 — 찾은 조각만": "No widening — only the pieces found", "찾으면 넘기는 글 — 앞뒤까지 넓힘": "Text sent when found — widened to its neighbors",
  "찾은 조각의 단위 핵심(글 · 수식은 단위 통째 · 표는 그 행 묶음) + 같은 절 앞뒤 조각을 384토큰까지": "the core of the piece's unit (text · formulas: whole unit · tables: that row group) + neighboring pieces of the same section up to 384 tokens",
  "같은 원본을 시험용으로 읽은 본에서 측정한 세 방식(참고)": "Three methods measured on a test reading of the same source (reference)", "적응형(지금 기본)": "Adaptive (current default)",
  "두 층(1차 대체)": "Two layers (1st fallback)", "고정 256(최종 대체)": "Fixed 256 (final fallback)", "위 칸의 정확도는 이 화면의 청크(AI 를 끄고 처리)로 측정한 값": "The accuracy above is measured on the chunks on this screen (processed with AI off)",
  "위 칸의 정확도는 이 화면의 청크(AI 를 켜고 처리)로 측정한 값": "The accuracy above is measured on the chunks on this screen (processed with AI on)", "AI 가 고친 글": "Text the AI changed",
  "판다스로 원본 칸 그대로(Docling · OCR 안 씀)": "Source cells as they are, with pandas (no Docling · no OCR)", "표 목록 — 자르지 않음": "Table list — not cut",
  "정형 표 파일 — 자르지 않고 표 카드 + 판다스 조회": "structured table file — not cut; table cards + pandas lookup", "시트 안에 표가 여럿이면 따로": "several tables in one sheet are kept apart",
  "표가 없는 시트는 카드 없음(「청크 밖 요소」 탭)": "sheets without tables get no card (“Outside any chunk” tab)", "표 카드(시트 · 열 이름 · 단위 · 행 이름) 중 가까운 것을 찾음": "Finds the closest table cards (sheet · column names · units · row names)",
  "찾은 카드의 표를 판다스로 열어 질문 낱말에 맞는 행 · 열 칸을 셀 주소 · 머리 · 단위와 함께 넘김(table_search.lookup)": "Opens the table of each card found with pandas and sends the row · column cells matching the question words, with cell addresses, headers and units (table_search.lookup)",
  "표 미리보기 · 원본 칸": "Table preview · source cells", 데이터: "Data", 목차: "Contents", "안내 · 설명": "Notes", "숨긴 시트": "Hidden sheet", "표 목록": "Table list",
  "그림 질문을 놓침 — 이 결과는 그림 설명 AI 를 끄고 처리해 차트 값 같은 그림 속 내용이 글로 없음": "Missed a picture question — this result was processed with picture AI off, so chart values and other picture content are not in the text",
  "콘텐츠 블록별 방식": "method per content block", "표 하나 + 캡션": "one table + caption", "각주 = 단위": "footnotes = unit", "안의 글은 조항 규칙": "text inside uses the clause rule",
  "표는 표 규칙": "tables use the table rule", "수식 통째": "formulas whole", "앞 문단 + 수식 + 같은 절 뒤 글": "paragraph before + formula + text after in the same section",
  "적응형 — 본문 · 표 · 조항처럼 내용 종류마다 다른 규칙 — 검증 완료 기본값 (정책 기본)": "Adaptive — a different rule per content kind (text, tables, clauses) — verified default (policy default)",
  "찾은 표 카드의 시트를 판다스로 열어 질문 낱말에 맞는 행 · 열 칸을 셀 주소 · 머리 · 단위와 함께(table_search.lookup)": "opens the sheet of each table card found with pandas and sends the row · column cells matching the question words, with cell addresses, headers and units (table_search.lookup)",
  "CSV 한 장": "one CSV sheet", "PDF 글자층": "PDF text layer", "그림 OCR": "image OCR", 글자: "characters", 읽음: "read", "수식 글 채움": "formula text filled", "수학 글자 바꿈": "math characters replaced",
  "스캔 페이지": "scanned pages", "읽은 쪽": "pages read", "AI 사용": "AI used",
  "분류 디시젼": "classify (decision)", 분류: "classify", "주요 내용": "Key points",
};
const num = "([\\d,.]+%?)";
const X = "((?:(?! · ).)+)";  // 「 · 」 를 넘지 않는 한 조각
const R = (s) => new RegExp("^" + s + "$");
// 원본 글 단위 자리(source_text 의 where) — 「빠진 자리」 안에서만(「표 3」 은 다른 곳에선 「표 청크 3개」)
const where = (w) => w.replace(/^문단 (\d+)$/, "paragraph $1").replace(/^표 (\d+)$/, "table $1").replace(/^블록 (\d+) (<\w+>)$/, "block $1 $2")
  .replace(/^슬라이드 (\d+)( 노트)?$/, (_, n, note) => `slide ${n}${note ? " notes" : ""}`);
const EN_RE = [
  [R(`시트 ${num}개`), "$1 sheets"], [R(`슬라이드 ${num}장`), "$1 slides"],  // 원본 크기(맨 위 요약)
  [/^기본: [\s\S]*$/, () => "Default: adaptive (adaptive@v1) — a rule per content kind\n1st fallback: two layers (layered@128)\nFinal fallback: fixed 256 (fixed@256)\nPlain text only: recursive 256\nLarge spreadsheets and structured CSV: not cut — table cards + pandas"],
  [/^(?:(?:([\d,]+)쪽|슬라이드 ([\d,]+)장|시트 ([\d,]+)개)짜리 )?(.+) 문서를 청크$/, (_, p, s, h, rest) => {
    const m = rest.match(/^(한국어|영어|스페인어|일본어|중국어|프랑스어|독일어) (.+)$/), size = p ? `${p}-page ` : s ? `${s}-slide ` : h ? `${h}-sheet ` : "";
    return `Split the ${size}${m ? `${tr0(m[1])} ` : ""}${tr0(m ? m[2] : rest)} document into`; }],
  [/^(.+) 파일에서 표$/, (_, a) => `In this ${a.split(" · ").map(tr0).join(", ")} file, found`],
  [/^이 문서에 적용한 방식: (.+)$/, (_, a) => `Method used for this document: ${tr0(a)}`],
  [/^(.+)\(기본 방식이 맞지 않아 바꿈 — (.+)\)$/, (_, a, b) => `${tr0(a)} (default didn't fit, switched — ${b})`],
  [/^「(.+)」(?:으로|로) 보고 잘랐습니다\.$/, (_, k) => `Cut as ${(KIND[k] ?? k).toLowerCase()}.`],
  [R(`질문 ${num}개 중 ${num}개에서 답의 근거를 모두 찾음`), "Found all the evidence for $2 of $1 questions"],
  [R(`품질 점검 — (.+)`), (_, a) => `Quality check — ${tr0(a)}`],
  [R(`경고 ${num}개`), "$1 warnings"], [R(`실패 ${num}개`), "$1 failed"], [R(`확인 못 한 항목 ${num}개`), "$1 items not checked"],
  [/^AI 사용 — \$(.+)$/, (_, a) => `AI used — $${a}`],
  [/^(읽기|설명) 안 함\((\w+) 키 없음\)$/, (_, w, c) => `${w === "읽기" ? "read" : "description"}: skipped (no ${c} key)`],
  [/^안 함\((\w+) 키 없음\)$/, "skipped (no $1 key)"],
  [/^AI 씀 · 비용 모름$/, "AI used · cost unknown"], [/^AI 사용 — 비용 모름$/, "AI used — cost unknown"], [/^AI 답 못 받음$/, "AI gave no answers"],
  [R(`AI 앱 답 기다림 ${num}곳`), "waiting for your AI app: $1"],
  [/^(scans|formulas|pictures|classify) AI 키 없음$/, (_, w) => `no AI key (${{scans: "scanned pages", formulas: "formulas", pictures: "pictures", classify: "classification"}[w]})`],
  [R(`AI 없이 처리 ${num}곳`), "processed without AI: $1"],
  [/^AI 가 고친 글 — 고치기 전 · 후 \((.+)곳\)$/, "Text the AI changed — before · after ($1 places)"],
  [R(`AI: ${X}`), (_, a) => "AI: " + a.replace(/분류 디시젼/g, "classify (decision)").replace(/분류/g, "classify").replace(/그림/g, "pictures").replace(/스캔/g, "scans").replace(/수식/g, "formulas")],
  [/^메뉴 · 머리말 · 꼬리말 같은 본문 밖 요소 ([\d,]+)개는 숨겼습니다 — 오른쪽 「청크 밖 요소」 탭에서 볼 수 있습니다\.$/, "$1 elements outside the main text (menus, headers, footers) are hidden — see the “Outside any chunk” tab on the right."],
  [/^어느 청크에도 들어가지 않은 원본 요소 ([\d,]+)개\. 제목 ([\d,]+)개는 청크 글이 아니라 제목 사다리로만 들어가 따로 셌습니다\.$/, "$1 source elements are not in any chunk. $2 headings are counted apart: they go into the heading path, not the chunk text."],
  [/^청크 ((?:#\d+ ?)+)$/, (_, a) => (a.trim().includes(" ") ? "Chunks " : "Chunk ") + a.trim()],
  [R(`${num} 토큰`), "$1 tokens"], [R(`${num}토큰`), "$1 tokens"], [R(`${num} 토큰까지`), "up to $1 tokens"], [R(`${num}위`), "Rank $1"], [R(`점수 ${num}`), "score $1"],
  [R(`${num} / ${num}쪽`), "page $1 / $2"], [R(`${num}쪽`), (_, n) => (n === "1" ? "1 page" : `${n} pages`)], [/^쪽 ([\d ]+)$/, (_, a) => (a.includes(" ") ? "pp. " : "p. ") + a], [R(`${num}개`), "$1"], [R(`${num}번`), "no. $1"],
  [/^(원본 )?문단 ([\d–]+)$/, (_, o, a) => `${o ? "source " : ""}paragraph${a.includes("–") ? "s" : ""} ${a}`], [/^(원본 )?줄 ([\d–]+)$/, (_, o, a) => `${o ? "source " : ""}line${a.includes("–") ? "s" : ""} ${a}`],
  [/^슬라이드 ([\d ]+)$/, (_, a) => (a.includes(" ") ? "slides " : "slide ") + a], [/^(원본 )?표 번호 (.+)$/, (_, o, a) => `${o ? "source " : ""}table no. ${a}`], [R(`표 카드 (#\\d+)`), "Table card $1"],
  [R(`시트 유형 ${X}`), "sheet type $1"], [R(`시트 ${X}`), "sheet $1"], [R(`칸 ${X}`), "cells $1"], [R(`열 ${X}`), "columns $1"], [R(`단위 ${X}`), "unit $1"], [R(`조각 ${X}`), "piece $1"], [R(`머리 줄 ${X}`), "header rows $1"],
  [R(`평균 ${num}`), "avg $1"], [R(`최대 ${num} 토큰`), "max $1 tokens"], [R(`구조 단위 ${num}개`), "$1 structure units"], [R(`청크 ${num}개`), "$1 chunks"], [R(`표 카드 ${num}개`), "$1 table cards"],
  [R(`시트 ${num}개`), "$1 sheets"], [R(`표 ${num}개 — 표마다 카드 하나`), "$1 tables — one card each"], [R(`다시 자른 단위 ${num}개`), "$1 units re-cut"],
  [R(`원본 글 포함률 조각 ${num}`), "source text covered by pieces $1"], [R(`원본 글 대조 글자 ${num}`), "source text match: characters $1"], [R(`숫자 ${num}`), "numbers $1"],
  [R(`PDF ${num}쪽`), "$1-page PDF"], [R(`파워포인트 슬라이드 ${num}장`), "$1-slide PowerPoint"], [R(`엑셀 시트 ${num}개`), "$1-sheet Excel"], [R(`그림\\((\\w+)\\) ${num}쪽`), "$2-page image ($1)"],
  [/^쪽 그림 없는 형식\((.+)\)$/, "no page images for this format ($1)"], [/^방식 (\w+)$/, "mode $1"], [/^요청 (\d+)번\(저장된 답 (\d+)\)$/, "$1 calls ($2 cached answers)"], [/^요청 (\d+)번$/, "$1 calls"], [R(`요청 ${X}`), (_, a) => `requested ${a === "없음(정책 기본)" ? "none (policy default)" : a}`],
  [R(`내용 종류마다 규칙 ${num}개 — 바로 아래 표`), "$1 rules, one per content kind — table just below"], [R(`품질 점검 통과 ${num}`), "quality check passed $1"],
  [/^잣대: 엄격 완전 근거\(넘긴 ([\d,]+)토큰 안에 필요한 근거 전부\)$/, "Measure: strict full evidence (all the needed evidence within the $1 tokens sent)"],
  [R(`정답 근거가 든 묶음이 ${num}위 안 ${num}`), "answer evidence in the top $1: $2"], [R(`평균 순위 점수\\(MRR\\) ${num}`), "mean reciprocal rank (MRR) $1"],
  [R(`검사한 구조 단위 ${num}개 중 문제 ${num}개(.*)`), (_, a, b, c) => `${b} of ${a} structure units had a problem${c.replace(/ → 고정 (\d+) 으로 대체 (\d+)/, " → $2 replaced with fixed $1")}`],
  [R(`한 단계 작게 ${num}`), "one size smaller $1"], [/^빠진 숫자: (.+)$/, "missing numbers: $1"], [/^빠진 자리: ([^—]+?)( — [\s\S]*)?$/, (_, w, h = "") => `missing at: ${where(w)}${h}`], [/^빠짐: ([\s\S]+)$/, "missing: $1"], [/^다른 칸에 섞임: ([\s\S]+)$/, "mixed into another cell: $1"], [/^칸이 갈림: ([\s\S]+)$/, "cell split: $1"],
  [/^(scans|formulas|pictures|classify|스캔 쪽|스캔 페이지|수식|그림) AI 실패 (\d+)개?$/, (_, w, n) => `${n} AI failures (${{scans: "scanned pages", "스캔 쪽": "scanned pages", "스캔 페이지": "scanned pages", 수식: "formulas", 그림: "pictures", classify: "classification"}[w] || w})`],
  [R(`이유: ${X}`), (_, a) => `reason: ${tr0(a)}`], [R(`본문 요소 ${num}개에 제목 ${num}개 — 제목이 안 잡힘`), "$2 headings for $1 text elements — headings not found"],
  [R(`제목 ${num}개 중 ${num}개가 ${num}자 넘음 — 본문이 제목으로 읽힘`), "$2 of $1 headings are over $3 characters — body text read as headings"],
  [/^(원본 )?제목 경로: (.+)$/, (_, o, a) => `${o ? "Source heading" : "Heading"} path: ${a}`], [/^시험지 (.+?) · 질문을 누르면 넘긴 조각이 목록 · 원본에 「넘김」으로 표시됩니다\.$/, "Question sheet $1 · Click a question to mark the pieces sent for it in the list and on the source (“sent”)."],
  [R(`시험지 ${X}`), "Question sheet $1"], [R(`놓친 질문: ${X}`), (_, a) => `missed questions: ${tr0(a)}`],
  [/^OCR 언어 (.+?)( \(자동\))?$/, (_, a, auto) => `OCR language ${tr0(a)}${auto ? " (auto)" : ""}`], [/^레이아웃 (.+?) \((.+)\)$/, (_, a, b) => `layout ${tr0(a)} (${segs(b) ?? b})`],
  [/^\.(\w+) 에는 해당 없음$/, "N/A for .$1"], [/^\.(\w+) 는 원본 글을 따로 읽는 길이 없음 — 읽기 점검 경고만 봄$/, "No separate source-text reader for .$1 — only reading-check warnings"],
  [R(`문자 비율 ${X}`), "script share $1"], [R(`임베딩 ${X}`), (_, a) => `embedding ${tr0(a)}`], [R(`모델 ${X}`), "model $1"], [R(`파일 ${X}`), "file $1"], [R(`종류 ${X}`), (_, a) => `type ${tr0(a)}`], [R(`근거 ${X}`), (_, a) => `basis ${tr0(a)}`],
  [/^그림: (.+)\((높음|낮음)\)$/, (_, a, b) => `figure: ${tr0(a)} (${b === "높음" ? "high" : "low"})`], [/^(로고|차트|다이어그램|불확실|모델|규칙|모델\+규칙|장식|사진|이미지 표|스캔 이미지|수식 이미지|신호 없음) ?(\d*)$/, (_, a, n) => ({ 로고: "logo", 차트: "chart", 다이어그램: "diagram", 불확실: "unsure", 모델: "model", 규칙: "rules", "모델+규칙": "model+rules", 장식: "decoration", 사진: "photo", "이미지 표": "table image", "스캔 이미지": "scanned image", "수식 이미지": "formula image", "신호 없음": "no signal" }[a] + (n ? " " + n : ""))],
  [R(`작아서 뺌 ${num}`), "too small, skipped $1"], [R(`설명함 ${num}`), "described $1"], [R(`확신 낮음 ${num}`), "low confidence $1"], [R(`그림 속 글로 채움 ${num}`), "filled from picture text $1"],
  [R(`(\\d+)차 Fallback: (.+)`), (_, n, a) => `fallback ${n}: ${a}`], [/^아래로 ([\d,]+)줄 더(.*)$/, (_, n, rest) => `${n} more rows below${rest ? " — when a question comes, pandas searches the whole table" : ""}`],
  [/^오른쪽으로 ([\d,]+)열 더(.*)$/, (_, n, rest) => `${n} more columns to the right${rest ? " — when a question comes, pandas searches the whole table" : ""}`],
  [/^(.+) — 원본 칸 그대로\(분홍 = 머리 줄\)$/, "$1 — source cells as they are (pink = header row)"], [/^(.+) — 표 없음$/, "$1 — no table"], [R(`${num}줄`), "$1 rows"],
  [/^크기 청크 (#\d+)$/, "size — chunk $1"], [/^전: ([\s\S]+)$/, "before: $1"], [/^후: ([\s\S]+)$/, "after: $1"],
  [/^순위대로 ([\d,]+)토큰까지 넘김 — 넘치는 묶음은 건너뛰고 다음 순위$/, "Sends in rank order up to $1 tokens — a unit that would overflow is skipped for the next rank"],
  [/^같은 절 문단을 (\d+)까지 담은 단위$/, "a unit holding paragraphs of the same section up to $1"],
  [/^조각은 문장이 길면\(평균 (\d+)토큰↑\) 단위 통째, 아니면 Recursive (\d+)$/, "pieces: whole unit if sentences are long (avg $1+ tokens), else Recursive $2"],
  [/^(\d+) 이하 통째$/, "whole if $1 or less"], [/^넘으면 행 길이로 (\d+)$/, "above that, by row length $1"], [/^(\d+) 행 묶음 \+ 머리 \+ 캡션$/, "$1 row groups + header + caption"],
  [/^항목 경계로 (\d+) 단위$/, "$1 units at item boundaries"], [/^(\d+) 조각$/, "$1 pieces"], [/^조 하나 = 단위\((\d+)까지$/, "one article = one unit (up to $1"],
  [/^넘으면 항 경계 (\d+) \+ 조 머리\)$/, "above that, at paragraph marks $1 + article head)"], [/^조각은 항 경계 (\d+) \+ 조 머리$/, "pieces: at paragraph marks $1 + article head"],
  [/^(\d+) 넘으면 Recursive (\d+)$/, "Recursive $2 above $1"], [/^(\d+) 이하면 단위 하나$/, "one unit if $1 or less"], [/^목록 (\d+)까지 통째$/, "lists whole up to $1"],
  [/^막대는 AI 로 읽은 시험용 본에서 측정한 값\((.+)$/, "bars are measured on a test reading made with AI ($1"], [/^탐색\) — 읽은 글이 달라 같지 않을 수 있음$/, "exploration) — the text read differs, so they may not match"],
  [/^글자층 대조 (.+)$/, "text-layer check $1"], [/^청킹 청킹 문제는 (.+)$/, (_, a) => `chunking — chunking problems are in ${a.replace("<이름>", "<name>")}`],
  [/^바로 앞 같은 절 글이 쌍점으로 끝나면\(목록 소개 글\) 그 앞 (\d+)토큰을 단위$/, "if the text just before in the same section ends with a colon (a list intro), its last $1 tokens go"],
  [/^조각마다 앞에\((.+)$/, "in front of every unit and piece ($1"], [/^판정 전\)$/, "not yet judged)"], [/^글 칸\((\d+)낱말 이상\) (.+) 미만인 CSV$/, "CSV with under $2 text cells ($1+ words)"],
  [/^채운 칸 ([\d,]+)개 이상인 엑셀$/, "Excel with $1+ filled cells"], [/^표 목록 — 정형 표 파일 — 자르지 않고 표 카드 \+ 판다스 조회 \(장부 (.+)\)$/, "Table list — structured table file — not cut; table cards + pandas lookup (ledger $1)"],
  [R(`어디서 ${X}`), (_, a) => `source: ${tr0(a)}`], [/^라틴 표시 글자 (.+)$/, "Latin accent letters $1"], [/^앞 ([\d,]+)곳만 보임 — 전부는 결과 폴더의 changes\.jsonl$/, "Only the first $1 shown — all of them are in changes.jsonl in the result folder"],
  [/^(.+?) ([\d,.]+%?)$/, (_, a, n) => (EN[a] ? `${EN[a]} ${n}` : null)],  // 「경고 2」 · 「본문 3」 처럼 낱말 + 숫자
];
const one = (t) => {
  if (t in EN) return EN[t];
  for (const [re, rep] of EN_RE) {
    const m = t.match(re);
    if (!m) continue;
    const out = typeof rep === "function" ? rep(...m) : t.replace(re, rep);
    if (out != null) return out;
  }
  return null;
};
// 「A · B · C」 → 조각마다(하나라도 바뀌면) · 앞뒤 ▸ ▾ 는 떼고 봄
function segs(t) {
  const [, pre = "", core, post = ""] = t.match(/^([▸▾✓–] )?([\s\S]*?)( ▸| ·)?$/);
  let out = one(core);
  if (out == null && core.includes(" · ")) {
    const parts = core.split(" · ").map((p) => one(p.trim()));
    if (parts.some((p) => p != null)) out = core.split(" · ").map((p, i) => parts[i] ?? p).join(" · ");
  }
  return out == null ? null : pre + out + post;
}
const tr0 = (t) => segs(t) ?? t;
function tr(s) {
  const t = s.trim();
  if (!t || !HG.test(t)) return s;
  const out = segs(t);
  return out == null ? s : s.replace(t, out);
}
function trNode(n) {
  if (n.nodeType === Node.TEXT_NODE) {
    if (n.parentElement && !n.parentElement.closest(SKIP)) { const v = tr(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
    return;
  }
  if (n.nodeType !== Node.ELEMENT_NODE || n.matches(SKIP)) return;
  for (const a of ATTRS) {
    const v = n.getAttribute(a);
    if (v && HG.test(v)) { const w = tr(v); if (w !== v) n.setAttribute(a, w); }
  }
  for (const c of n.childNodes) trNode(c);
}
const i18nWatch = new MutationObserver((list) => {
  for (const m of list) {
    if (m.type === "childList") m.addedNodes.forEach(trNode);
    else if (m.type === "characterData") trNode(m.target);
    else if (m.type === "attributes") trNode(m.target);
  }
});
fetch("../experiments/results/index.json", { cache: "no-cache" }).then((r) => r.json()).then((j) => {
  if (j.lang !== "en") return;
  document.documentElement.lang = "en";
  trNode(document.body);
  i18nWatch.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}).catch((e) => console.warn("화면 언어를 못 읽음 — 한국어로 둠", e));
