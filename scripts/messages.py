"""사람이 보는 문장표 — 영어 · 한국어 짝(2026-12-13 공개판). 언어는 설정 파일(settings.py)의 lang · 없으면 LANG 환경 변수(ko… 면 한국어, 아니면 영어).
새 문장 = MESSAGES 에 줄 하나 · 코드에서는 t("키", 값=…). 아직 옮기지 않은 안내 · 경고는 코드 안 한국어 그대로(설명서 조각 때 차례로)."""
import importlib
import json
import os
import re

MESSAGES = {
    # 멈춤 · 경고(2026-12-13 공개 전 점검 — 영어 화면에 한국어로 남던 것)
    "no_file": ("File not found: {path}", "파일이 없습니다: {path}"),
    "no_folder": ("Folder not found: {path}", "폴더가 없습니다: {path}"),
    "pages_from_docx": ("--pages-from is only for a Word (.docx) file, given a PDF with the same content: {path}",
                        "--pages-from 은 워드(.docx)에 같은 내용의 PDF 파일을 줄 때만 씁니다: {path}"),
    "selective_needs_figures": ("--pictures claude-selective needs figure types (it can't be used with --figures none)",
                                "--pictures claude-selective 는 그림 종류가 필요합니다(--figures none 과 같이 못 씀)"),
    "method_not_allowed": ("Not a method you can choose: {method} — choose from: {choices} (the old comparison methods are for the research tools only)",
                           "고를 수 없는 청킹 방식: {method} — 쓸 수 있는 것: {choices} (옛 비교 실험 방식은 실험 도구에서만)"),
    "policy_shape": ('Policy file {path}: wrong shape — expected {{"default": method, "files": [{{"match": glob, "method": method}}]}}',
                     '정책 파일 {path}: 모양이 틀림 — {{"default": 모드, "files": [{{"match": glob, "method": 모드}}]}}'),
    "policy_content": ("Policy file {path}: content is wrong — {err} · {shape}", "정책 파일 {path}: content 가 틀림 — {err} · {shape}"),
    "ledger_not_auto": ("Rules ledger: {what} {mode} ({id}) is not “verified · automatic” — {status}",
                        "규칙 장부: {what} {mode}({id})가 「검증 완료 · 자동」이 아님 — {status}"),
    "cant_read": ("Docling could not read this file ({why}) and its text can't be pulled out another way: {suffix}",
                  "Docling 이 이 파일을 못 읽었고({why}) 글만 뽑을 방법도 없습니다: {suffix}"),
    "embed_unfinished": ("Rebuilding the vectors with {model} stopped halfway — run batch.py again with --embed {model} (or the model you used before): {out}",
                         "벡터를 {model} 로 다시 만들다 멈췄습니다 — batch.py 를 --embed {model} 로(또는 쓰던 모델로) 다시 돌리세요: {out}"),
    "chroma_bge_batch": ("The Chroma index takes BGE-M3 vectors only — if you changed --embed, search without --chroma (full comparison)",
                         "Chroma 색인은 BGE-M3 벡터만 받습니다 — --embed 를 바꿨으면 --chroma 없이(전수 비교 검색)"),
    "chroma_bge_search": ("The Chroma index takes BGE-M3 vectors only — this result folder uses {model}, so search without --chroma",
                          "Chroma 색인은 BGE-M3 벡터만 받습니다 — 이 결과 폴더는 {model} 라 --chroma 없이 찾으세요"),
    "where_needs_chroma": ("--where works only together with --chroma", "--where 는 --chroma 와 함께 씁니다"),
    "nothing_to_search": ("No documents to search — process some with batch.py first: {out}", "검색할 문서가 없습니다 — 먼저 batch.py 로 처리하세요: {out}"),
    "no_units": ("⚠ No two-layer unit file — sending only the pieces found: {name}", "⚠ 두 층 단위 파일이 없음 — 찾은 조각만 넘김: {name}"),
    "chroma_differs": ("The Chroma collection settings differ: {have} ≠ {want} — use another folder, or delete it and sync again (the index is rebuilt from the result folder)",
                       "Chroma 컬렉션 설정이 다름: {have} ≠ {want} — 다른 폴더를 쓰거나 지우고 다시 sync(색인은 결과 폴더에서 다시 만듦)"),
    "store_unreadable": ("Can't read the result folder (missing or no access) — the index is left as it is: {out}",
                         "결과 폴더를 읽을 수 없음(없거나 접근 불가) — 색인은 그대로: {out}"),
    "store_empty": ("The result folder has no chunk files at all — stopped instead of deleting everything (to really delete, use store.py remove): {out}",
                    "결과 폴더에 청크 파일이 하나도 없음 — 모두 지우지 않고 멈춤(정말 지우려면 store.py remove): {out}"),
    "need_db": ("--db <Chroma folder> is needed", "--db <Chroma 폴더> 가 필요합니다"),
    "export_skip": ("Skipped {stem}: no converted document (docling.json) — a text-only result", "건너뜀 {stem}: 변환한 문서(docling.json)가 없음 — 글만 뽑은 결과"),
    "export_not_mine": ("{out} was not made by the export, so it is not deleted — move it and run again", "{out} 는 내보내기가 만든 폴더가 아니라 지우지 않습니다 — 옮기고 다시 돌리세요"),
    "cache_trimmed": ("Cache trimmed: {got}", "캐시 정리: {got}"),
    "no_key": ('No key found. Set it in {env}, or on a Mac add it in a terminal: security add-generic-password -U -a "$USER" -s {service} -w',
               '키가 없습니다. {env} 환경 변수에 넣거나, 맥이면 터미널에서 넣으세요: security add-generic-password -U -a "$USER" -s {service} -w'),
    "skip_scan": ("Scanned pages keep their OCR text", "스캔 페이지는 OCR 글 그대로 둡니다"),
    "skip_formula": ("Formulas keep Docling's text", "수식은 Docling 글 그대로 둡니다"),
    "skip_picture": ("Going on without picture descriptions", "그림 설명 없이 갑니다"),
    "skip_vote": ("Document classification ({role}) uses the rules only", "문서 분류({role})는 규칙만 씁니다"),
    "key_found": ("Found the {name} key ({where}, {n} characters). The value is not printed.", "{name} 키를 찾았습니다({where}, {n}자). 값은 출력하지 않습니다."),
    "key_env": ("environment variable", "환경변수"), "key_chain": ("keychain", "키체인"),
    "store_desc": ("Chroma index (optional) — mirrors a batch result folder", "Chroma 색인(선택) — batch 결과 폴더를 비춤"),
    "store_target": ("sync: result folder · remove: doc_key", "sync: 결과 폴더 · remove: doc_key"),
    "store_db": ("Chroma folder (sync: default <result folder>/chroma)", "Chroma 폴더(sync 기본 <결과 폴더>/chroma)"),
    "read_warn": ("⚠ Reading check: {w}", "⚠ 읽기 점검: {w}"),
    # 처음 고르기 · 설정
    "q_lang": ("Language / 언어:\n  1. English\n  2. 한국어\nChoose / 고르기 [1]: ", "Language / 언어:\n  1. English\n  2. 한국어\nChoose / 고르기 [1]: "),
    "q_ai": ("How should AI be used?\n  1. Free — no AI (default)\n  2. My API key — Claude · Gemini read scans, formulas and pictures (paid, billed to your key)\n  3. My AI app, no key — Claude Code · Codex look at the pictures and write the answers\n  4. Any other AI — an address in the OpenAI format (OpenAI · Ollama · LM Studio · vLLM · OpenRouter …)\nChoose [1]: ",
             "AI 를 어떻게 쓸까요?\n  1. 무료 — AI 안 씀 (기본)\n  2. 내 키로 — Claude · Gemini 가 스캔 · 수식 · 그림을 읽음 (유료 · 내 키로 청구)\n  3. 키 없이 내 AI 앱으로 — Claude Code · Codex 가 그림을 보고 답을 적음\n  4. 다른 AI 아무거나 — OpenAI 형식 주소 (OpenAI · Ollama · LM Studio · vLLM · OpenRouter …)\n고르기 [1]: "),
    "key_hint": ("Keys are read from ANTHROPIC_API_KEY / GEMINI_API_KEY (or the macOS keychain, see scripts/gemini_key.py). They are never written to the settings file. A step whose key is missing runs without AI.",
                 "키는 ANTHROPIC_API_KEY · GEMINI_API_KEY 환경 변수(또는 맥 키체인 · scripts/gemini_key.py)에서 읽습니다. 설정 파일에는 적지 않습니다. 키가 없는 단계는 AI 없이 돕니다."),
    "app_hint": ("No key needed. A run saves what the AI should read (picture + question) to a task folder; your AI app (Claude Code · Codex) writes the answers, then run again to use them.",
                 "키가 필요 없습니다. 돌리면 AI 가 읽을 것(그림 + 질문)을 할 일 폴더에 남기고, AI 앱(Claude Code · Codex)이 답을 적은 뒤 다시 돌리면 그 답을 씁니다."),
    "q_url": ("AI address, ending in /v1 (e.g. http://localhost:11434/v1 for Ollama · https://api.openai.com/v1): ",
              "AI 주소, /v1 로 끝남 (예: Ollama 는 http://localhost:11434/v1 · OpenAI 는 https://api.openai.com/v1): "),
    "q_model": ("Model name at that address (pick one that can see pictures, e.g. llava · qwen2.5vl · gemma3): ",
                "그 주소의 모델 이름 (그림을 볼 수 있는 모델로, 예: llava · qwen2.5vl · gemma3): "),
    "url_hint": ("If the address needs a key, put it in CHUNKING_LAB_AI_KEY (or the macOS keychain item chunking-lab-ai); it is never written to the settings file. Pictures, scanned pages and formulas are sent to that address. A model that cannot see pictures gives useless answers, so pick a vision model.",
                 "주소에 키가 필요하면 CHUNKING_LAB_AI_KEY 환경 변수(또는 맥 키체인 항목 chunking-lab-ai)에 넣으세요. 설정 파일에는 적지 않습니다. 그림 · 스캔 페이지 · 수식이 그 주소로 갑니다. 그림을 못 보는 모델은 엉뚱한 답을 하니 그림을 보는 모델로 고르세요."),
    "bad_url": ("The AI address must start with https:// (http:// only for this computer or your home network), have no user name or password in it, and needs a model name (--ai-url · --ai-model)",
                "AI 주소는 https:// 로 시작해야 하고(http:// 는 이 컴퓨터 · 집 안 네트워크만), 주소 안에 아이디 · 비밀번호를 넣지 않으며, 모델 이름이 있어야 합니다 (--ai-url · --ai-model)"),
    "embed_fn_not_mine": ("{out} was embedded with the function {fn}, which is not the one in your settings — it is not run (it could be anyone's code). If it is yours: uv run python scripts/settings.py --embed {fn}",
                          "{out} 는 함수 {fn} 로 임베딩됐는데 내 설정의 함수가 아닙니다 — 실행하지 않습니다(누구 코드인지 모름). 내 것이면: uv run python scripts/settings.py --embed {fn}"),
    "other_folder": ("{out} already holds the results of another folder ({got}) — give this folder its own place with --out, so searches do not mix them",
                     "{out} 에는 이미 다른 폴더({got})의 결과가 있습니다 — 섞여서 검색되지 않게 --out 으로 이 폴더만의 자리를 주세요"),
    "same_name_other": ("{out} already holds the result of another file with the same name ({got}) — give this file its own place with --out, or use batch.py for a folder",
                        "{out} 에는 이미 이름이 같은 다른 파일({got})의 결과가 있습니다 — 덮어쓰지 않게 --out 으로 이 파일만의 자리를 주거나, 폴더는 batch.py 로 돌리세요"),
    "lab_only": ("This is an old research command; it needs {name}.py, which is only in the research lab repository",
                 "옛 실험 명령입니다 — {name}.py 가 있어야 하는데, 그 파일은 실험실 저장소에만 있습니다"),
    "app_todo": ("{n} AI tasks are waiting for answers in {dir} (this run only) — each <name>.json says the picture and question, write the answer to <name>.answer.txt, then run the same command again",
                 "AI 할 일 {n}개가 {dir} 에서 답을 기다립니다(이번 명령 것만) — <이름>.json 에 그림과 질문, 답은 <이름>.answer.txt 에 적고 같은 명령을 다시 돌리세요"),
    "q_embed": ("Embedding for search?\n  1. BGE-M3 — on this computer, one-time 2.3 GB download, best in our tests (default)\n  2. Another Hugging Face model — type its name (a small model downloads less)\n  3. My own function — file.py:function, calls any service (OpenAI · Gemini · your server …)\n  4. None — chunk only, search in your own system (no 2.3 GB download)\nChoose [1]: ",
                "검색용 임베딩을 어떻게 할까요?\n  1. BGE-M3 — 내 컴퓨터에서 · 처음 한 번 2.3GB 받음 · 우리 시험에서 제일 좋았음 (기본)\n  2. 다른 허깅페이스 모델 — 이름을 입력 (작은 모델이면 받는 양도 작음)\n  3. 내 함수 — 파일.py:함수 · 아무 서비스나 부름 (OpenAI · Gemini · 회사 서버 …)\n  4. 안 씀 — 청킹만 하고 검색은 내 시스템에서 (2.3GB 안 받음)\n고르기 [1]: "),
    "q_embed_2": ("Hugging Face model name (e.g. intfloat/multilingual-e5-small): ", "허깅페이스 모델 이름(예 intfloat/multilingual-e5-small): "),
    "q_embed_3": ("Your function as file.py:function — it gets a list of texts and returns one vector per text: ",
                  "내 함수를 파일.py:함수 로 — 글 목록을 받아 글마다 벡터 하나를 돌려줌: "),
    "func_hint": ("Your function decides where the text goes: if it calls an online service, your chunks are sent there.",
                  "글을 어디로 보낼지는 내 함수가 정합니다. 인터넷 서비스를 부르면 청크 글이 그 서비스로 갑니다."),
    "embed_none": ("Embedding is off for this result folder (setup: none), so there is nothing to search — pick one with uv run python scripts/settings.py --embed <name> and run batch.py again: {out}",
                   "이 결과 폴더는 임베딩을 끄고(설정 none) 만들어서 검색할 벡터가 없습니다 — uv run python scripts/settings.py --embed <이름> 으로 고르고 batch.py 를 다시 돌리세요: {out}"),
    "embed_fn_bad": ("Embedding function {spec}: {why}", "임베딩 함수 {spec}: {why}"),
    "saved": ("Saved: {path}\nChange any time: uv run python scripts/settings.py · this run only: --ai / --no-ai · --embed",
              "저장했습니다: {path}\n언제든 바꾸기: uv run python scripts/settings.py · 이번 한 번만: --ai / --no-ai · --embed"),
    "notice_free": ("AI is off (free). To choose: uv run python scripts/settings.py",
                    "AI 는 꺼져 있습니다(무료). 고르기: uv run python scripts/settings.py"),
    "bad_file": ("The settings file is broken: {path} — run uv run python scripts/settings.py to choose again",
                 "설정 파일이 깨졌습니다: {path} — uv run python scripts/settings.py 로 다시 고르세요"),
    "key_stays": ("Your saved AI key stays with {old} — it won't be sent to the new address. If the key belongs to the new address, run: settings.py --ai-key-here",
                  "저장된 AI 키는 {old} 에 그대로 둡니다 — 새 주소로는 보내지 않습니다. 키가 새 주소의 것이면: settings.py --ai-key-here"),
    "key_not_sent": ("⚠ Your saved AI key belongs to {old}, not to this address — sending without it. If it is this address's key: settings.py --ai-key-here",
                     "⚠ 저장된 AI 키는 {old} 의 것이라 이 주소로는 보내지 않습니다(키 없이 보냄). 이 주소의 키면: settings.py --ai-key-here"),
    "h_key_here": ("Send the saved AI key to the current AI address (url mode)", "저장된 AI 키를 지금 AI 주소로 보내게 함(url 모드)"),
    "gone_results": ("Removed the results of {n} document(s) no longer in the input folder (so search won't show them).",
                     "입력 폴더에서 사라진 문서 {n}개의 결과를 지웠습니다(검색에 안 나오게)."),
    "h_settings": ("Choose the language, how AI is used and the embedding (saved once per person). With no options, asks.",
                   "언어 · AI 쓰는 방식 · 임베딩 고르기(사람마다 한 번 저장) — 옵션이 없으면 물어봄"),
    # 명령 설명
    "d_pipeline": ("One document → chunk file", "문서 하나 → 청크 파일"),
    "d_batch": ("Every document under a folder → chunks · vectors · job log", "폴더 아래 문서 전부 → 청크 · 벡터 · 작업 기록"),
    "d_search": ("Find the pieces that answer a question in a result folder", "결과 폴더에서 질문에 맞는 조각 찾기"),
    # pipeline · batch 같은 옵션
    "ocr_lang": ("OCR language for PDFs and images (e.g. iso:ko) — if omitted, chosen per file",
                 "PDF · 그림 OCR 언어(예: iso:ko) — 안 주면 파일마다 스스로 정함"),
    "method": ("Pick the chunking mode yourself (default: Router — {default}, fallback {fallback})",
               "처리 모드를 직접 고름(안 주면 Router · 정책 기본 {default} · Fallback {fallback})"),
    "policy_file": ("Your policy file (JSON · default · files[match · method]) — applied before the automatic choice",
                    "사용자 정책 파일(JSON · default · files[match · method]) — 자동보다 먼저"),
    "ai": ("Turn every AI step on (--ai) or off (--no-ai) for this run — if omitted, your saved setting · options given one by one win",
           "이번 실행만 AI 단계를 모두 켬(--ai) · 끔(--no-ai) — 안 주면 저장된 설정 · 따로 준 옵션이 이김"),
    "scans": ("Fix scanned PDF pages with Claude (paid)", "PDF 스캔 페이지 글을 Claude 로 고칠지(유료)"),
    "formulas": ("Re-read PDF formulas with Claude (paid)", "PDF 수식을 Claude 로 다시 읽을지(유료)"),
    "pictures": ("Describe and straighten pictures with Claude (paid · selective = only complex or uncertain pictures · candidate)",
                 "그림 설명 · 누운 그림 바로 세우기를 Claude 로 할지(유료 · selective = 복잡하거나 불확실한 그림만 · 후보)"),
    "classify": ("Document layout — rules only (free) | vote of rules · decision · Haiku (paid · about $0.0007 a document)",
                 "문서 레이아웃 — 규칙만(무료) | 규칙 · 디시젼 · Haiku 셋 중 둘 투표(유료 · 문서당 약 $0.0007)"),
    "repair": ("Repair only where parsing went wrong (default rules = only when it beats the PDF text layer · ocr is unverified · ai is paid)",
               "파싱 문제 자리만 복구(기본 rules = 원본 글자층과 대 봐서 나아질 때만 · ocr 는 검증 안 됨 · ai 는 유료 · 승인)"),
    "figures": ("Picture types — record (default) · typed = rewrite picture text by type (candidate)",
                "그림 종류 나누기 · 기록(기본) · typed = 종류별로 그림 글을 바꿈(후보)"),
    "pages_from": ("A PDF with the same content as the Word file — page numbers are borrowed from it",
                   "워드 파일과 같은 내용의 PDF — 쪽 번호를 여기서 빌려 옴"),
    # batch 만
    "workers": ("Documents at once (processes — each loads its own Docling models, so memory grows · default 1 = one by one)",
                "문서를 동시에 몇 개(프로세스 — 하나마다 Docling 모델을 따로 올려 메모리가 큼 · 기본 1 = 차례로)"),
    "ai_retrying": ("⏳ The AI isn't answering ({why}) — retrying with growing waits. This can take a while.",
                    "⏳ AI 가 응답하지 않습니다({why}) — 기다리는 시간을 늘려 가며 다시 보내는 중입니다. 잠시 걸릴 수 있습니다."),
    "ai_item_failed": ("⚠ AI failed ({what}: {why}) — that part goes on without AI.",
                       "⚠ {what} AI 실패({why}) — 그 부분은 AI 없이 처리하고 계속합니다."),
    "ai_breaker_open": ("⚠ AI failed {n} times in a row — the rest of this run goes on without AI (with batch --workers, this worker only). Run again later (batch: --redo-problems).",
                        "⚠ AI 가 잇달아 {n}번 실패했습니다 — 이번 실행의 나머지는 AI 없이 처리합니다(batch --workers 면 이 일꾼만). 나중에 다시 돌리세요(batch: --redo-problems)."),
    "ai_without_done": ("⚠ Processed without AI: {n} ({parts}) — run again and only those are sent to the AI.",
                        "⚠ AI 없이 처리한 곳 {n}곳({parts}) — 다시 돌리면 그곳만 AI 에 다시 보냅니다."),
    "batch_without_ai": ("⚠ Files with parts processed without AI: {n} — run again with --redo-problems to send only those.",
                         "⚠ AI 없이 처리한 곳이 있는 파일 {n}개 — --redo-problems 로 다시 돌리면 그 파일만 다시 보냅니다."),
    "ai_workers": ("AI requests sent at once inside one document (default 4 · CHUNKING_LAB_AI_WORKERS) — × workers",
                   "한 문서 안에서 동시에 보내는 AI 요청 수(기본 4 · CHUNKING_LAB_AI_WORKERS) — 문서 병렬이면 × workers"),
    "embed": ("Embedding: a Hugging Face name, your function as file.py:function, or none (chunk only) · default from setup (BAAI/bge-m3) — changing it re-embeds this result folder · search.py uses the same",
              "임베딩: 허깅페이스 이름 · 내 함수 파일.py:함수 · none(청킹만) · 기본은 처음 고른 것(BAAI/bge-m3) — 바꾸면 이 결과 폴더의 벡터를 모두 다시 만듦 · search.py 가 같은 것을 씀"),
    "embed_batch": ("Embedding batch size (memory)", "임베딩 묶음 크기(메모리)"),
    "b_chroma": ("Also sync a Chroma index at the end (optional · the JSONL and vector files stay the source)",
                 "끝에 Chroma 색인도 맞춤(선택 · store.py sync · 결과 폴더의 JSONL · 벡터는 그대로)"),
    "no_pick": ("Turn off picking one of a DOCX/PDF pair with the same content (process both)",
                "같은 내용 DOCX/PDF 짝 고르기를 끔(둘 다 처리)"),
    "redo": ("Redo only files with failed quality checks, failed AI or fallbacks (AI cache: only failed calls are sent again)",
             "끝났어도 품질 점검 실패 · AI 실패 · 대체가 남은 파일만 다시(AI 캐시로 실패한 곳만 새로 부름)"),
    "embed_too_long": ("⚠ {n} pieces exceed the embedding model's input limit of {limit} tokens (counted with BGE-M3 tokens) — the rest is not searched: {name}",
                       "⚠ 조각 {n}개가 임베딩 모델 입력 한도 {limit}토큰을 넘음(BGE-M3 토큰으로 센 값) — 뒤는 검색에 안 쓰임: {name}"),
    "re_embed": ("Embedding model {old} → {new}: re-made {n} vectors (chunks unchanged)", "임베딩 모델 {old} → {new}: 벡터 {n}개를 다시 만듦(청크는 그대로)"),
    "progress": ("[{done}/{total}] {state} {path} · {sec:.1f}s", "[{done}/{total}] {state} {path} · {sec:.1f}초"),
    "끝": ("done", "끝"), "건너뜀": ("skipped", "건너뜀"), "실패": ("failed", "실패"),
    "batch_done": ("— done {done} · skipped {skipped} · failed {failed} · log {log}", "— 끝 {done} · 건너뜀 {skipped} · 실패 {failed} · 기록 {log}"),
    "q_line": ("Quality check {doc} · {method}: {items}", "품질 점검 {doc} · {method}: {items}"),
    "q_ok": ("all passed", "모두 통과 · 해당 없음 · 값"),
    "ocr_pick": ("OCR language {tag} — {where}", "OCR 언어 {tag} — {where}"),
    "ocr_unknown": ("Could not tell the OCR language (too little text in the text layer · scanned pages tried: {pages}) — give it, e.g. --ocr-lang iso:en",
                    "OCR 언어를 정하지 못했습니다(글자층 글이 모자람 · 읽어 본 스캔 쪽: {pages}) — --ocr-lang iso:ko 처럼 주세요"),
    "export_usage": ("usage: uv run python scripts/export_result.py <pipeline or batch result folder> …",
                     "사용법: uv run python scripts/export_result.py <파이프라인 · batch 결과 폴더> …"),
    "doc_done": ("{path} · {n} chunks · method {method} · {why}", "{path} · 청크 {n}개 · 방식 {method} · {why}"),
    "doc_table": ("{path} · structured table — not chunked (table list · read with tables.read at question time)",
                  "{path} · 정형 표 — 자르지 않음(표 목록 · 질문 때 tables.read)"),
    "export_done": ("Documents: {n} → experiments/results/index.json · screen http://localhost:8770/viewer/",
                    "문서 {n}개 → experiments/results/index.json · 화면 http://localhost:8770/viewer/"),
    # search 만
    "k": ("Most groups to return (default: until 2,000 tokens)", "넘길 묶음 수 상한(없으면 2,000토큰이 찰 때까지)"),
    "s_chroma": ("Chroma folder (made by store.py sync) — search through Chroma (optional · default compares every vector)",
                 "Chroma 폴더(store.py sync 로 만든 것) — 주면 Chroma 로 찾음(선택 · 기본은 전수 비교)"),
    "rerank": ("Reranker (Hugging Face cross-encoder name · your choice · downloaded on first use) — re-orders only the top 30",
               "재정렬 모델(허깅페이스 cross-encoder 이름 · 쓰는 사람이 고름 · 처음 쓸 때 내려받음) — 1차 위 30개만 다시 줄 세움"),
    "hit": ("{n}. {doc} · pages {pages} · score {score:.3f} · {tokens} tokens\n   {text}", "{n}. {doc} · 쪽 {pages} · 점수 {score:.3f} · {tokens}토큰\n   {text}"),
    "where": ('Metadata filter (Chroma · JSON), e.g. \'{"format": "pdf", "pages": {"$contains": 3}}\'',
              '메타 필터(Chroma · JSON) 예: \'{"format": "pdf", "pages": {"$contains": 3}}\''),
}


# 엔진이 기록에 쓰는 한국어 낱말(품질 점검 항목 · 상태 · 고른 까닭 · OCR 언어 출처) — 화면 줄에서만 영어로(기록 파일은 그대로)
WORDS_EN = {"그림": "pictures", "스캔 페이지": "scanned pages", "검증": "answer check", "파싱 누락": "parsing loss", "청킹 누락 · 중복": "chunk loss · overlap", "구조": "structure", "표": "tables", "수식": "formulas",
            "그림 · 캡션": "pictures · captions", "위치 · 메타": "location · metadata", "임베딩 잘림": "embedding cut-off",
            "두 층 관계": "two-layer links", "Fallback": "fallback", "통과": "pass", "경고": "warning", "실패": "fail",
            "확인 불가": "can't check", "해당 없음": "n/a", "값": "value", "검증 완료 기본값": "verified default", "분류": "classification", "분류 디시젼": "classification decision",
            "요청한 방식": "requested method", "사용자가 고름": "your choice", "본문 글 없음": "no body text",
            "PDF 글자층(pypdfium2)": "PDF text layer (pypdfium2)", "글 파일 그대로": "the text file as is", "그림 OCR": "image OCR", "PDF 글자층": "PDF text layer", "못 정함": "unknown"}


def word(text: str, lang: str | None = None) -> str:
    """기록용 한국어 낱말을 화면 언어로 — 모르는 낱말은 그대로"""
    if (lang or ui_lang()) == "ko":
        return text
    if " → " in text:  # 고른 까닭 사슬(pipeline.fall — 「까닭 → 방식」)
        return " → ".join(word(part, lang) for part in text.split(" → "))
    for pat, f in WHY_EN:
        if m := re.fullmatch(pat, text):
            return f(m)
    return WORDS_EN.get(text, text)


WHY_EN = [  # 기록 낱말 중 값이 끼는 모양(pipeline.choose · fall · plain_fallback)
    (r"스캔 (\d+)쪽 OCR", lambda m: f"OCR of scanned page {m[1]}"),
    (r"(\S+) 적용 안 됨\((.*)\)", lambda m: f"{m[1]} doesn't apply ({word(m[2], 'en')})"),
    (r"(\S+) 자르기 실패\((.*)\)", lambda m: f"{m[1]} failed to cut ({m[2]})"),
    (r"Docling 변환 실패\((.*)\)", lambda m: f"Docling conversion failed ({m[1]})"),
    (r"글만 뽑아\((.*)\) (\S+ \d+)", lambda m: f"text only ({word(m[1], 'en')}) {m[2]}"),
]


READ_EN = [  # 읽기 점검 경고(read_check.check — 기록은 한국어 그대로 · 터미널에만 영어)
    (r"요소 0개 — 읽은 글이 없음", lambda m: "0 elements — no text was read"),
    (r"일부 쪽만 변환됨 — (.+)", lambda m: f"only some pages were converted — {m[1]}"),
    (r"세우지 못한 누운 스캔 쪽 (\d+)개", lambda m: f"{m[1]} sideways scanned pages could not be turned upright"),
    (r"스캔 쪽 AI 가 못 읽은 칸 (\d+)개", lambda m: f"{m[1]} cells on scanned pages the AI could not read"),
    (r"(스캔 쪽|수식|그림) AI 실패 (\d+)개", lambda m: f"{m[2]} AI failures ({ {'스캔 쪽': 'scanned pages', '수식': 'formulas', '그림': 'pictures'}[m[1]]})"),
    (r"수식에 모델 혼잣말 (\d+)개\((.+)\)", lambda m: f"{m[1]} formulas where the model talked to itself ({m[2]})"),
    (r"글의 (\S+) 가 OCR 인데 AI 가 다시 읽지 않음 — 깨진 글 의심", lambda m: f"{m[1]} of the text is OCR and the AI did not re-read it — it may be garbled"),
    (r"제목 (\d+)개 중 (\d+)개가 (\d+)자 넘음 — 본문이 제목으로 읽힘", lambda m: f"{m[2]} of {m[1]} headings are over {m[3]} characters — body text was read as headings"),
    (r"본문 요소 (\d+)개에 제목 (\d+)개 — 제목이 안 잡힘", lambda m: f"{m[2]} headings for {m[1]} body elements — headings were not picked up"),
]


def read_word(text: str, lang: str | None = None) -> str:
    """읽기 점검 경고 한 줄을 화면 언어로 — 모르는 모양은 그대로"""
    if (lang or ui_lang()) == "ko":
        return text
    return next((f(m) for pat, f in READ_EN if (m := re.fullmatch(pat, text))), text)


def ui_lang() -> str:
    """설정 파일의 lang → 없거나 못 읽으면 LANG 환경 변수(설정을 검사하는 건 settings.load 몫 — 여기서 멈추면 그 오류 문장도 못 냄)"""
    import settings
    try:
        got = json.loads(settings.PATH.read_text(encoding="utf-8")).get("lang")
    except (OSError, ValueError, AttributeError):
        got = None
    return got if got in ("en", "ko") else "ko" if os.environ.get("LANG", "").lower().startswith("ko") else "en"


def t(key: str, lang: str | None = None, **values) -> str:
    en, ko = MESSAGES[key]
    text = ko if (lang or ui_lang()) == "ko" else en
    return text.format(**values) if values else text  # 값이 없으면 그대로 — 예시 JSON 의 { } 를 건드리지 않게


def lab_only(name: str):
    """실험실 저장소에만 있는 모듈(옛 실험 명령줄용) — 공개판에서는 「모듈 없음」 대신 한 줄로 멈춤"""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name != name:  # 그 모듈 안에서 다른 것이 없음 — 숨기지 않음
            raise
        raise SystemExit(t("lab_only", name=name)) from None
