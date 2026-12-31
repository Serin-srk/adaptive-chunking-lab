<p align="center">
  <img src="docs/img/banner.svg" width="880" alt="Adaptive Chunking Lab: chunks each document by its structure, then retrieves the evidence">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2b4080" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.13-2b4080" alt="Python 3.13">
  <a href="https://github.com/docling-project/docling"><img src="https://img.shields.io/badge/built%20on-Docling-f39ab9" alt="Built on Docling"></a>
  <img src="https://img.shields.io/badge/docs-English%20%C2%B7%20%ED%95%9C%EA%B5%AD%EC%96%B4-f39ab9" alt="Docs in English and Korean">
</p>

<p align="center"><b>English</b> · <a href="README.ko.md">한국어</a></p>

Point it at any document — PDF, Word, PowerPoint, Excel, a web page, a scanned image — and it hands back RAG chunks cut the way each part of that document needs. Tables stay tables, lists stay lists, and numbered clauses stay with their article title. One command, no per-format code, no chunk-size tuning.

It also searches them: ask `scripts/search.py` a question and it returns the chunks that hold the answer's evidence, up to a 2,000-token budget — the retriever half of RAG ([how](#searching-a-folder)). It does not write the answer itself; pass those chunks to whatever model you use.

## Why use it

<table>
<tr><td width="50%" valign="top">📄 <b>One tool for every document</b><br>PDF, Word, PowerPoint, Excel, CSV, HTML, Markdown and scans go through one command and come out in one chunk format. It works out a scan's OCR language by itself and treats big spreadsheets as tables you query.</td><td width="50%" valign="top">🧩 <b>Cut the way the document is built</b><br>Tables stay tables, lists stay lists, clauses keep their article title. It checks its own output and re-cuts only the parts that failed. There is nothing to tune.</td></tr>
<tr><td width="50%" valign="top">🔎 <b>Brings back the whole answer</b><br>Where fixed 256-token chunks split a table from its header, it keeps them together. Compared with fixed 256-token chunks, the share of questions whose evidence comes back in full is 12.5 points higher on Wikipedia tables and 5 to 6 points higher on papers and Korean documents.</td><td width="50%" valign="top">🧭 <b>You can see what it did</b><br>Every chunk points back to its page, slide or cell. Each document records which method was chosen and why, plus a quality report, all viewable in your browser.</td></tr>
<tr><td width="50%" valign="top">🔒 <b>Your documents stay on your computer</b><br>With AI off (the default) nothing is sent anywhere, and there is no telemetry. The network is used only to download and check models (details below).</td><td width="50%" valign="top">🤖 <b>AI only if you want it</b><br>Turn it on to re-read scans, formulas and pictures, with your own API key, the AI app you already use, or a model on your own computer.</td></tr>
</table>

![The result screen: the original page with each chunk drawn on top, the list of chunks on the left, and why each one was cut that way on the right](docs/img/viewer.png)

<details>
<summary>🔒 When the network is used</summary>

**Your documents stay on your computer.** With AI off (the free mode) nothing is sent anywhere: no telemetry, no usage statistics. The network is used only for models, which are downloaded the first time a feature needs them: Docling's layout and table models and the embedding model from Hugging Face, and the OCR models from ModelScope (modelscope.cn) the first time a scan is read. After that, each run still asks Hugging Face whether those models have a newer version; the request carries the model names plus what every Hugging Face request carries (library, Python and torch versions in the user agent, and your Hugging Face login token if you have saved one), never your documents. Once the models are downloaded, set `HF_HUB_OFFLINE=1` to stop that check too. (If you plug in your own embedding function, your chunks go wherever that function sends them.)

</details>

## Try it in three commands

You need [uv](https://docs.astral.sh/uv/) and Python 3.13 (uv will fetch Python for you if it is missing).

```bash
git clone https://github.com/Serin-srk/adaptive-chunking-lab && cd adaptive-chunking-lab
uv sync
uv run python scripts/pipeline.py examples/library-report.docx
```

> [!TIP]
> The first time you run it in a terminal, it asks three questions — which language you want the messages in, whether to use AI (the default is no), and which embedding to use for search (the default is BGE-M3; pick "none" if you only want the chunks). Your answers are saved to `~/.config/chunking-lab/settings.json`, and you can change them any time with `uv run python scripts/settings.py`.

The first run also downloads Docling's layout and table models (about 1 GB). After that it works offline, except that reading the first scanned page downloads the OCR models and the first `batch.py` run downloads the embedding model (see below). On the sample report you should see something like this:

```
Quality check library-report · adaptive@v1: all passed
experiments/pipeline/library-report.chunks.jsonl · 6 chunks · method adaptive@v1 · verified default
```

The sample is a made-up annual report from a small library: a few sections, a chart, a budget table and a numbered list of rules. Open the `.chunks.jsonl` file and you will see the budget table in one piece and the three rules together under their heading, instead of being cut wherever token 256 happened to land.

## Searching a folder

To process a whole folder and search it:

```bash
uv run python scripts/batch.py examples
uv run python scripts/search.py "How many items can a member borrow at once?"
```

```
1. library-report · pages [2] · score 0.641 · 75 tokens
   # 3. House rules changed this year  1. Members may borrow up to 12 items at a time, up from 8. ...
2. library-report-ko · pages - · score 0.620 · 75 tokens
   # 3. 올해 바꾼 이용 규칙  1. 한 번에 빌릴 수 있는 책을 8권에서 12권으로 늘렸습니다. ...
```

The search uses [BGE-M3](https://huggingface.co/BAAI/bge-m3) embeddings by default, which is why an English question also finds the Korean copy of the same rule. BGE-M3 is a 2.3 GB download the first time you run `batch.py`. At setup you can pick something else instead:

<details>
<summary>Other embedding choices</summary>

- **another Hugging Face model**, by name (a small one downloads less);
- **your own function**, written as `file.py:function`. It gets a list of texts and returns one vector per text, so it can call any service: OpenAI, Gemini, your company's server, a local Ollama;
- **none**, if you only want the chunks and will search them in your own system. Chunking alone needs only BGE-M3's tokenizer (about 20 MB), not the 2.3 GB model.

```python
# my_embed.py
def embed(texts):
    ...  # call any embedding service here
    return vectors  # one list of numbers per text
```

```bash
uv run python scripts/settings.py --embed my_embed.py:embed   # saved
uv run python scripts/batch.py examples --embed none          # this run only
```

</details>

Changing the embedding rebuilds the vectors in that result folder, and `search.py` always uses the embedding the folder was built with. To add a re-ranker, run `search.py --rerank <cross-encoder name>`.

`batch.py` remembers what it has done (in `experiments/batch/jobs.sqlite`), so you can stop it and run it again; it only processes the files that are left. After updating from an older version, run it once more to add titles to PDFs you already processed.

## How it decides

For each document, Docling turns the file into a structured tree. Adaptive Chunking Lab groups that tree into blocks — text, heading, table, clause, list, figure, formula, or a mix — and applies a rule for each kind:

| Block | What it does |
|---|---|
| Text | Paragraphs of the same section, cut at sentence boundaries |
| Table | Whole table with caption if it fits in 512 tokens; otherwise groups of rows, each with the header repeated, plus the section row it sits under and any short footnote |
| Clause | One article with its paragraphs; long ones split at paragraph and item boundaries, article title repeated |
| List | Split only between items, with the sentence that introduces the list attached |
| Figure | Caption plus description (or the text inside the picture) as one piece |
| Formula | The formula together with the sentences around it |

Each chunk carries two texts. The small piece (`embed`) is what gets embedded and matched against a question. When a piece matches, search hands the model the whole unit it belongs to (`send`) — the full table, the full article — plus nearby text from the same section, up to a 2,000-token budget. Small pieces are good for finding things; whole units are good for answering.

For PDFs, the document title and the nearest heading are also put in front of each chunk when its vector is made, so search knows what the chunk is about. The chunk file itself doesn't change. Research papers are left out ([what it changed](#what-adding-the-title-changes)).

After cutting, every document goes through a quality check: is any text from the source missing, did a table lose its header, did a chunk get too long for the embedding model. A unit that fails is re-cut smaller. If the adaptive method fails on a document altogether, it falls back to a simpler two-layer method, and then to plain fixed 256-token chunks, and the reason is written down in `<name>.meta.json`.

## Using AI (optional)

Without AI, everything runs locally and costs nothing. Scanned pages keep whatever OCR read, and pictures keep only their captions and the words inside them.

With AI, a model reads what the free mode is bad at: it re-reads formulas, writes a short description of each picture (with the numbers on a chart), and corrects the text of scanned pages against the page image. In my reading tests it made a clear difference on formulas and pictures:

![Reading accuracy with AI off vs on (Claude Haiku 5.5). Formulas read fully correctly 16.7% to 95.2%, pictures correctly described 0% to 100%.](docs/img/ai-effect.svg)

| What it reads | Test | AI off (free) | AI on (Claude Haiku 5.5) |
|---|---|---|---|
| Formulas | 42 formulas from 8 PDFs, read fully correctly | 7 (25 more partly correct: fractions and superscripts flattened) | **40** |
| Pictures | 28 pictures, correct description | no description, only the caption and the words in the picture | **28** (none made up) |

The model is Claude Haiku 5.5, with effort set per job: high for scanned pages and pictures, medium for formulas and the document-type vote. The tests used the same settings. These are small tests, and I tuned the method on this same material, so read them as what it can do rather than a promise. On 4 documents it had never seen, it read 25 of 31 formulas fully correctly. These numbers measure reading, not search. I checked search once, on the papers below: AI on made no real difference there (see [Does it actually help?](#does-it-actually-help)). Cost when I measured (November 2026): about $0.003 per scanned page, $0.15 per 1,000 formulas and $0.51 per 1,000 pictures.

**Clean scans mostly don't need it.** The free OCR used to lose whole lines of Korean text; that is fixed (December 2026). On 20 pages I had not tuned on, it read this share of characters correctly, with AI off:

| Scanned pages, AI off | Before the fix | Now |
|---|---|---|
| Korean, clean (10 pages) | 77.7% | **99.5%** |
| Korean, degraded (same pages, blurred and tilted) | 72.5% | **94.1%** |
| English, clean (10 pages) | 95.7% | **99.9%** |
| English, degraded (same pages) | 98.7% | **99.7%** |

These scans were made by turning PDF pages into images; I have not tested real paper scans in Korean. I also have not re-measured AI correction on top of the fixed OCR, so I can't say how much it still adds. Degraded Korean scans have the most room left.

There are three ways to turn it on:

<details>
<summary>Your key · your AI app · any other AI, in detail</summary>

- **Your own API key.** Set `ANTHROPIC_API_KEY` in your environment and choose "my API key" in `settings.py`. Calls are billed to your key, and each run writes the token count and estimated cost into `meta.json`. Every change the AI makes to the text is logged with the before and after in `<name>.changes.jsonl`. To tell what kind of document it is, the run also sends short excerpts from the start, middle and end (for a PDF, its first, middle and last pages) to Claude, and to Google's Gemini API as well if `GEMINI_API_KEY` is set; without a Gemini key that vote runs without Google.
- **Your AI app, no key.** If you use Claude Code or Codex, choose "my AI app". A run then leaves the pictures and questions in a task folder for that command (it prints the folder), the app looks at them and writes the answers, and the next run uses those answers. It is slower, but it needs no key and uses the plan you already pay for.
- **Any other AI, by address.** Choose "any other AI" and give an address in the OpenAI format and a model name: OpenAI itself, OpenRouter, or a model on your own computer through Ollama, LM Studio or vLLM (for Ollama the address is `http://localhost:11434/v1`). If the address needs a key, put it in `CHUNKING_LAB_AI_KEY`; it is never written to the settings file, and it is sent only to the address you first chose it for (if you change the address, run `settings.py --ai-key-here` to send the key there). Pick a model that can see pictures. A local model sends nothing off your computer. In my test a small local vision model (Gemma 4 on mlx-vlm) got the numbers on a chart right and read all 58 formulas of a paper, 7 of them with a bracket written wrong, but could not fix scanned pages; those keep their OCR text, and nothing breaks. The address must be `https://`, except on your own computer or local network.

</details>

To switch AI on or off for a single run without changing your settings, add `--ai` or `--no-ai` to the command.

If the AI service is busy or can't be reached, each call is tried up to four times (three retries, with growing waits). A picture or page that still fails keeps the text read without AI, and after three failures in a row the rest of the run goes on without AI instead of waiting on every item (with `--workers`, each worker counts its own). The terminal says so as it happens, the end of the run says how many places went without AI, and the result screen shows the same count. Run it again later and only the places that failed are sent again, because answers already received come from the cache (with the cache off, `CHUNKING_LAB_AI_CACHE=off`, every place is sent again). For a folder, add `--redo-problems`; otherwise finished files are skipped.

## Using it from Claude Code or Codex

You do not have to remember any of the commands above. Open this folder in Claude Code or Codex and just say what you want: "chunk the PDFs in my reports folder", "use it for free", "you read the pictures", "switch to Korean". The instructions the app follows are in [`.claude/skills/chunking-lab/SKILL.md`](.claude/skills/chunking-lab/SKILL.md). The first time, the app will ask you the same three questions in chat.

## Does it actually help?

I measured it on public benchmarks, and the honest answer is "yes against fixed-size chunks, roughly even to slightly behind a good recursive splitter."

The metric is strict: for each question, do the chunks that fit in a 2,000-token budget contain *all* of the evidence needed to answer it? Every method gets the same embedding model and the same search. The chart and the full table were measured before [titles were added](#what-adding-the-title-changes).

**All numbers below are from the free mode:** AI off, the free BGE-M3 embedding running on your own computer, no re-ranker and no paid API. The scores are well below 100, mostly because of the search, not the chunking. I also scored a perfect search that picks the chunks holding the most evidence first, within the same budget and the same grading. With it, adaptive, fixed 256 and recursive 256 chunks all held the full evidence for 98–100% of the English questions and for every Korean one. Papers were 99–100%. So nearly all of what is lost happens when the free embedding ranks the right chunk too low. Papers suffer most, because questions like "Which dataset do they use?" match words found all over the paper. A stronger embedding or a re-ranker of your choice (`search.py --rerank`) could gain more, but I have not measured that here. Turning AI on does not help either: I ran the 40 papers once with AI on (Haiku re-read 239 formulas and described 110 pictures, for $0.14), and the paper score moved from 62.7 to 64.7 on the full search path and from 63.7 to 62.7 on chunks alone, both within the noise. AI makes the reading better, but papers lose points on ranking, not reading.

![Share of questions whose evidence was all found in the retrieved chunks: Adaptive Chunking Lab vs fixed 256-token chunks. English all 76.2 vs 72.4, Wikipedia tables 85.0 vs 72.5, research papers 63.7 vs 57.8, Korean documents 94.9 vs 89.8, financial reports 95.7 vs 93.5, Wikipedia text 68.2 vs 68.2.](docs/img/benchmark.svg)

<sub>Public benchmark (UDA, Allganize), free mode, compared with the common fixed 256-token default. It is ahead on every set except one where it ties. Against a recursive splitter tuned to 256 tokens it is roughly even to slightly behind overall — the full table, losses included, is right below.</sub>

<details>
<summary>The full table, losses included</summary>

On a public benchmark — English documents from [UDA](https://huggingface.co/datasets/qinchuanhui/UDA-QA) (papers, Wikipedia pages, Wikipedia tables, financial reports) and Korean documents from [Allganize RAG-Evaluation-Dataset-KO](https://huggingface.co/datasets/allganize/RAG-Evaluation-Dataset-KO), AI off:

| Set | Questions | Adaptive | Fixed 256 | Recursive 256 | HybridChunker 256 | Semantic |
|---|---|---|---|---|---|---|
| English, all | 341 | 76.2 | 72.4 | **80.6** | 76.8 | 41.1 |
| — Wikipedia tables | 40 | **85.0** | 72.5 | 77.5 | 80.0 | 25.0 |
| — Wikipedia text | 107 | 68.2 | 68.2 | **78.5** | 66.4 | 47.7 |
| — Papers | 102 | 63.7 | 57.8 | **68.6** | **68.6** | 27.5 |
| — Financial reports | 92 | 95.7 | 93.5 | **97.8** | 96.7 | 55.4 |
| Korean | 98 | **94.9** | 89.8 | 93.9 | 92.9 | 43.9 |

Adaptive chunking scores 3.8 points above fixed 256-token chunks in English and 5.1 in Korean, with the largest gain on tables. On English overall, though, it scores 4.4 points below LangChain's recursive splitter at 256 tokens, almost all of it on long Wikipedia answers. The table compares chunks only. With the full search path (whole units sent to the model), the gap shrinks to 2.3 points, which is inside the noise. On the same path, two fresh English samples pointed in opposite directions: adaptive scored 77.0 against 75.3 on the first (283 questions) and 72.6 against 77.2 on the second (281 questions). Across all three samples (905 questions), adaptive is 1.8 points behind. Docling's own HybridChunker at 256 tokens comes out about level with adaptive: 0.6 points higher in English, 2.0 lower in Korean.

I tried two fixes for the English gap (smaller text pieces plus re-ranking, and re-ranking only papers and financial reports). Each looked good on the development set, and each missed the bar I had written down in advance when tested on a new sample, so neither went in.

For papers I also tried free picking rules that need no extra model: picking fewer near-duplicate chunks (MMR), and sending each found chunk's neighbors along (for every document, and for papers only). None lifted papers much without pulling another set down (Korean or Wikipedia tables): inside the same 2,000-token budget, reordering only trades one right answer for another, so none went in.

</details>

### What adding the title changes

A row from a table doesn't say whose table it is. Putting the document title in front of the chunk fixes that. Share of questions whose evidence was all found (%):

| PDFs | Questions | Without title | With title |
|---|---|---|---|
| Wikipedia tables | 62 | 74.2 | **83.9** |
| Wikipedia text | 158 | 78.5 | **87.3** |
| Korean documents | 98 | 91.8 | 93.9 (two questions) |
| Financial reports | 866 | 88.1 | 88.1 |

It helps when the question names a person or a product. It changes nothing when the question doesn't, as with most of the financial ones.

<details>
<summary>Limits, and how to do it in your own system</summary>

- This improves search, not chunking. Other chunkers gain from it too: on 8 electronics datasheets (47 questions), mine went from 19 to 30 found and recursive 256 from 17 to 35.
- The title is the first heading in the file, so it can be wrong. It was right for 38 of 60 Wikipedia pages but only 2 of 25 financial reports.
- Papers went from 62.4 to 60.0 on 85 questions. That could be noise, so I left them out.
- Free mode, full search path, each question searched inside its own document. The English files are new samples; the Korean questions are the same as in the table above. Only PDFs were tested.
- To do the same with your own embedding: put `search_title` from `<name>.meta.json` and the chunk's last `headings` entry in front of `embed`, joined with ` > `. Skip it if either is empty, and use it once if they are the same.

</details>

## What you get

For a document `report.pdf`, the pipeline writes:

| File | What is in it |
|---|---|
| `report.chunks.jsonl` | One chunk per line: `embed` (text to embed), `send` (text to give the model), `headings`, `pages`, `loc` (where in the source: PDF coordinates, slide number, sheet and cell, ...) |
| `report.meta.json` | Which method was used and why, the title used for search (`search_title`), the document's structure, AI use and cost |
| `report.quality.json` | The ten quality checks and what they found |
| `report.docling.json` | Docling's parsed document, so every chunk can be traced back to the source |

To look at the result in a browser — the original page with chunks drawn on top, in the language you picked at setup:

```bash
uv run python scripts/export_result.py experiments/pipeline
uv run python -m http.server 8770 --bind 127.0.0.1
```

Then open http://localhost:8770/viewer/.

## Limits

- I have only run it on macOS (Apple Silicon). It should work on Linux but has not been tested there; Windows has not been tested either.
- Hangul word-processor files (`.hwp` · `.hwpx`) are not read: Docling has no reader for them. Save them as PDF or Word first.
- A large scanned PDF is slow and memory-hungry. A 176-page report took about 10 GB of memory to convert.
- A scanned page that is mostly numbers and was scanned upside down can come out badly garbled: the OCR may not notice that the page is upside down.
- What the commands print (progress, warnings, errors, `--help`) and the result screen follow the language you chose. The notes written inside the result files (`meta.json` and the like) stay in Korean.

## Benchmark data

The comparison uses two public datasets. Neither is copied into this repository; only my scores are published here.

- **UDA** — [qinchuanhui/UDA-QA](https://huggingface.co/datasets/qinchuanhui/UDA-QA), CC BY-SA 4.0. Hui, Lu and Zhang, *UDA: A Benchmark Suite for Retrieval Augmented Generation in Real-world Document Analysis*, [arXiv:2406.15187](https://arxiv.org/abs/2406.15187) (2024).
- **Allganize RAG-Evaluation-Dataset-KO** — [allganize/RAG-Evaluation-Dataset-KO](https://huggingface.co/datasets/allganize/RAG-Evaluation-Dataset-KO), MIT. The documents themselves are public PDFs linked from the dataset; 25 of the 63 could still be downloaded when I fetched them.

## License

MIT. The sample documents in `examples/` were made for this project (`examples/make_samples.py` rebuilds them); the names and numbers in them are invented.
