---
name: chunking-lab
description: Chunk documents (PDF, Word, PowerPoint, Excel, HTML, Markdown, images) for RAG with this repository's Docling-based engine, search the result, and set it up in plain words — language (English/Korean) and how AI is used (free / my API key / no key, this AI app reads the pictures / any other AI by address — OpenAI, Ollama, LM Studio). Use when the user asks to chunk, split or process documents or a folder, to search chunked documents, or to change the language or AI mode ("use it for free", "turn AI on", "you read the pictures", "use my Ollama", "switch to English").
---

# Adaptive Chunking Lab — use it by talking

Reply in the user's language. Run every command from the repository root. Never ask for, read, print or store API keys: a user who wants the key mode sets keys in their own terminal (see `scripts/gemini_key.py`).

## 1. First: is it set up?

```bash
uv run python scripts/settings.py --show
```

`{}` means not set up yet. Ask the user three short questions in chat (one message), then save the answers:

1. Language — English or Korean (match the language they are writing in as the suggestion).
2. How should AI be used?
   - **free** — no AI at all; scanned pages keep OCR text, pictures get only the text inside them (default)
   - **key** — their own Claude / Gemini API key reads scans, formulas and pictures (paid, billed to their key)
   - **app** — no key: you (this AI app) look at the pictures and write the answers; it uses their app subscription and takes longer on picture-heavy documents
   - **url** — any other AI: an address in the OpenAI format plus a model name (OpenAI, OpenRouter, or Ollama · LM Studio · vLLM on their computer — Ollama is `http://localhost:11434/v1`). A key, if needed, goes in `CHUNKING_LAB_AI_KEY`, never in chat or the settings file. The key is sent only to the address first chosen; after changing the address, `settings.py --ai-key-here` moves it (only if the user says the key belongs to the new address). The model must be able to see pictures
3. Embedding for search?
   - **BAAI/bge-m3** — on their computer, one-time 2.3 GB download, best in our tests (default)
   - **another Hugging Face name** — e.g. a smaller model
   - **their own function** `file.py:function` — gets a list of texts, returns one vector per text; it can call any service (OpenAI, Gemini, their server, Ollama). Offer to write that small file for them; say their chunks go to that service
   - **none** — chunk only, they search in their own system (no 2.3 GB download)

```bash
uv run python scripts/settings.py --lang en|ko --ai free|key|app --embed <choice>
uv run python scripts/settings.py --ai url --ai-url <address> --ai-model <model>   # for url
```

## 2. Change it any time, in plain words

| The user says (any language) | Run |
|---|---|
| "use it for free", "no AI" | `settings.py --ai free` |
| "use my API key" | `settings.py --ai key` (remind them where keys go) |
| "you read the pictures", "no key, use Claude/Codex" | `settings.py --ai app` |
| "use ChatGPT / Ollama / my local model / this address" | `settings.py --ai url --ai-url <address> --ai-model <model>` (ask for the address and model name if missing) |
| "switch to English / 한국어로" | `settings.py --lang en` / `--lang ko` |
| "use OpenAI / Gemini / my own embedding", "no search, just chunks" | `settings.py --embed <file.py:function>` (write the function with them) / `--embed none` |
| "just this once with / without AI" | add `--ai` or `--no-ai` to the run below — the saved setting stays |

Say in one line what changed.

## 3. Run

| Task | Command |
|---|---|
| one document | `uv run python scripts/pipeline.py <file>` |
| a whole folder | `uv run python scripts/batch.py <folder>` (results under `experiments/batch`) |
| search a folder's result | `uv run python scripts/search.py "<question>"` |

Report the last lines of the output in plain words (how many chunks, which method, anything marked ⚠).

## 4. App mode: you read the pictures

When the AI mode is `app`, a run prints a line like `N AI tasks are waiting for answers in <folder> (this run only)`. That folder belongs to this one command; open nothing outside it (other folders next to it hold other jobs' documents). Then:

1. If N is more than 30, tell the user the number and ask before you start (it uses their usage and time).
2. For each `<name>.json` in that printed folder that has no `<name>.answer.txt` yet (the folder holds only this run's questions): read it, look at `<name>.png` (if `image` is not null), and answer `question` exactly as it asks — same format, same language rules. Some questions want plain sentences, some want a JSON object; copy text and numbers exactly as they appear and never guess what you cannot read.
3. Write only the answer to `<name>.answer.txt` (the name in `write_answer_to`). If you cannot read the picture, write an empty file — that item is then kept without AI.
4. Run the same command again (same file or folder, so it finds the same task folder; documents that were waiting are processed again with your answers). A new round can ask follow-up questions (for example, first whether a page is upright, then its text). Repeat until no tasks are waiting — at most 3 rounds — and report what was done.

Do not edit any other file in the task folder or the results.
