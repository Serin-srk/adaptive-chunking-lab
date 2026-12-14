// 화면은 그리기만 한다 — 통계·경고·반영률·짝 청크는 scripts/export_run.py 가 계산해 run.json 에 넣는다.
// 문서 글은 textContent 로만 넣는다 (innerHTML 금지: 원본 글 속 태그가 실행되지 않게).
const EXP = "../experiments/results/", RESULTS = "../experiments/results/";  // 결과 탭 = scripts/export_result.py
const state = { exp: EXP, index: null, runs: [], run: null, runId: null, strategy: "hybrid@256", other: "hierarchical",
  compare: false, size: 256, chunk: 0, page: 1, tab: "detail", view: "result" };  // 첫 화면 = 결과(2026-12-11)
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "style") Object.assign(node.style, v);
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children) if (c != null) node.append(c);
  return node;
}

const strat = (key = state.strategy) => state.run.strategies[key];
const chunks = () => strat().chunks;
const other = () => state.other;
const label = (key) => state.run.strategies[key].method.label;
const shownKeys = () => (state.compare ? [state.strategy, state.other] : [state.strategy]);
const fmt = (n) => (n == null ? "—" : Number(n).toLocaleString("ko-KR"));
// 한 방식의 토큰 기준 칸: 크기를 정한 방식은 그 크기, 길이 제한 없는 방식은 가장 큰 목표(v1 은 한도 하나)
const limitOf = (key = state.strategy) => {
  const m = state.run.meta;
  return strat(key).method.size ?? (m.sizes ? Math.max(...m.sizes) : m.max_tokens);
};

async function loadJSON(path) {
  const res = await fetch(path, { cache: "no-cache" });  // 실험을 다시 내보내면 바로 새 결과가 보이게
  if (!res.ok) throw new Error(`${path} ${res.status}`);
  return res.json();
}

async function loadSet(path) {
  state.exp = path;
  try {
    state.index = await loadJSON(path + "index.json");
    state.runs = state.index.runs ?? [];
  } catch {
    state.runs = [];
  }
  $("app").hidden = $("board").hidden = $("search").hidden = !state.runs.length;
  $("empty").hidden = !!state.runs.length;
  if (!state.runs.length) return;
  await openRun(state.runs[0].id);
  renderView();
}

async function init() {
  $("nav-toggle").addEventListener("click", () => setNav($("docnav").hidden));
  $("nav-search").addEventListener("input", renderNavList);
  $("nav-search").addEventListener("keydown", (e) => {  // Enter = 맨 위 문서 열기
    if (e.key === "Enter") $("nav-list").querySelector(".nav-doc")?.click();
  });
  $("size-select").addEventListener("change", (e) => { state.size = Number(e.target.value); state.chunk = 0; renderAll(); });
  $("strategy-select").addEventListener("change", (e) => setStrategy(e.target.value));
  $("other-select").addEventListener("change", (e) => { state.other = e.target.value; renderAll(); });
  $("compare-toggle").addEventListener("click", () => { state.compare = !state.compare; renderAll(); });
  document.querySelectorAll("[data-view]").forEach((b) =>
    b.addEventListener("click", () => switchView(b.dataset.view)));  // result.js — 결과 · 실험은 읽는 폴더가 다름
  document.querySelectorAll("[data-tab]").forEach((b) =>
    b.addEventListener("click", () => { state.tab = b.dataset.tab; renderTabs(); }));
  $("prev-page").addEventListener("click", () => goPage(state.page - 1));
  $("next-page").addEventListener("click", () => goPage(state.page + 1));
  document.addEventListener("keydown", onKey);
  await loadSet(isResult() ? RESULTS : EXP);
}

// 화면: 결과(result · 기본 · 메뉴에 이것만 — 2026-12-11) · 실험 청킹(doc) — 검색 · 성적 · 모델 · 평가는 메뉴에서 숨김(2026-12-03). 방식 고르기는 실험 청킹 · 검색에, 비교는 실험 청킹에만.
function renderView() {
  const v = state.view, board = ["board", "models", "evaluation"].includes(v);
  document.querySelectorAll(".result-only").forEach((n) => { n.hidden = !isResult(); });
  document.querySelectorAll(".lab-only").forEach((n) => { n.hidden = isResult(); });
  $("current").classList.toggle("compact", isResult());  // 결과 탭은 기본 이름만 — 대체 목록은 title(current.js)
  document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === v)));
  document.querySelectorAll(".doc-only").forEach((n) => { n.hidden = v !== "doc"; });
  document.querySelectorAll(".pick-only").forEach((n) => { n.hidden = board || isResult(); });
  $("other-field").hidden = v !== "doc" || !state.compare;
  $("size-field").hidden = board || !state.run.meta.sizes;
  $("run-meta").hidden = board || isResult();  // 결과: 파일 · 버전은 「처리 세부 정보」 안(2026-12-11)
  $("app").hidden = v !== "doc" && !isResult();
  $("search").hidden = v !== "search";
  $("board").hidden = v !== "board";
  $("models").hidden = v !== "models";
  $("evaluation").hidden = v !== "evaluation";
  if (v === "evaluation") $("evaluation").replaceChildren(...renderEvaluation(state.index));  // 문서 전체
  if (v === "models") showModels();
  if (v === "board") $("board").replaceChildren(...renderBoard(state.index, state.run.meta.name, openFromBoard));  // 지금 문서만
  if (v === "search") renderSearch();
}

function setStrategy(key) {
  if (key === state.other) state.other = state.strategy;  // 비교 대상과 같아지면 서로 바꾼다
  state.strategy = key;
  state.chunk = 0;
  state.q = 0;  // 결과 「검색 시험」에서 고른 질문
  renderAll();
}

function fillSelect(select, keys, value) {
  select.replaceChildren(...keys.map((k) => el("option", { value: k }, `${label(k)} (${state.run.strategies[k].method.source})`)));
  select.value = value;
}

async function openFromBoard(row) {
  state.view = "doc";
  state.strategy = row.strategy;
  if (row.size) state.size = row.size;
  await openRun(row.run);
  renderView();
}

async function openRun(id) {
  state.runId = id;
  const r = state.runs.find((x) => x.id === id);
  $("nav-current").textContent = r ? `${pretty(folderOf(r))} / ${r.name}` : "";
  state.run = await loadJSON(`${state.exp}${encodeURIComponent(id)}/run.json`);
  state.chunk = 0;
  state.q = 0;  // 결과 「검색 시험」에서 고른 질문
  state.page = state.run.pages[0]?.no ?? 1;
  renderAll();
  $("app").scrollTop = 0;  // 목록 scrollIntoView 가 화면째 내려 결과 맨 위(처리 흐름)가 가려졌음
}

function onKey(e) {
  if (e.key === "Escape" && !$("docnav").hidden) { setNav(false); $("nav-toggle").focus(); return; }
  if (["SELECT", "INPUT"].includes(e.target.tagName)) return;
  const moves = { ArrowLeft: () => goPage(state.page - 1), ArrowRight: () => goPage(state.page + 1),
    ArrowUp: () => pick(state.strategy, state.chunk - 1), ArrowDown: () => pick(state.strategy, state.chunk + 1) };
  if (moves[e.key]) { e.preventDefault(); moves[e.key](); }
}

function goPage(no) {
  if (!state.run.pages.some((p) => p.no === no)) return;
  state.page = no;
  renderPage();
}

// 청크 고르기 — 다른 전략 쪽 청크를 누르면 그 전략이 기준이 된다
function pick(key, i) {
  const list = strat(key).chunks;
  if (i < 0 || i >= list.length) return;
  const switched = key !== state.strategy;
  if (switched && key === state.other) state.other = state.strategy;
  state.strategy = key;
  state.chunk = i;
  if (list[i].boxes[0] && state.run.pages.some((p) => p.no === list[i].boxes[0].page)) state.page = list[i].boxes[0].page;
  if (switched) return renderAll();
  renderList();
  renderPage();
  renderTabs();
}

function renderAll() {
  const m = state.run.meta;
  $("run-meta").textContent = m.sizes
    ? `docling ${m.docling} · 토크나이저 ${m.tokenizer} (모델 한도 ${fmt(m.model_limit)}) · 원본 ${m.source}`
    : `docling ${m.docling} · 토크나이저 ${m.tokenizer} (한도 ${m.max_tokens}) · 원본 ${m.source}`;
  $("size-field").hidden = !m.sizes || state.view === "board";
  if (state.view === "search") renderSearch();  // 방식·크기·문서를 바꾸면 검색 탭도 따라감
  if (m.sizes) fillSizes(m.sizes);
  // 고른 크기로 자른 방식 + 길이 제한 없는 방식만 (v1 은 크기 묶음이 없어 전부)
  const keys = Object.keys(state.run.strategies).filter((k) => !state.run.strategies[k].skipped
    && (!m.sizes || [state.size, null].includes(state.run.strategies[k].method.size)));
  const base = state.strategy.split("@")[0];
  const same = m.sizes ? `${base}@${state.size}` : base;  // 크기·세트를 바꿔도 같은 방식을 이어서 본다
  if (keys.includes(same)) state.strategy = same;
  if (!keys.includes(state.strategy)) state.strategy = keys[0];
  if (!keys.includes(state.other) || state.other === state.strategy) state.other = keys.find((k) => k !== state.strategy);
  fillSelect($("strategy-select"), keys, state.strategy);
  fillSelect($("other-select"), keys.filter((k) => k !== state.strategy), state.other);
  $("strategy-count").textContent = `청킹 방식 ${keys.length}개`;
  $("compare-toggle").setAttribute("aria-pressed", String(state.compare));
  $("other-field").hidden = !state.compare || state.view !== "doc";
  if (isResult()) renderResultCards(); else { renderKpis(); renderMethod(); }
  renderList();
  renderPage();
  renderTabs();
}

function fillSizes(sizes) {
  if (!sizes.includes(state.size)) state.size = sizes[0];
  $("size-select").replaceChildren(...sizes.map((n) => el("option", { value: n }, `${n} 토큰`)));
  $("size-select").value = String(state.size);
}

function renderMethod() {
  const keys = shownKeys();
  const line = (label, desc, params) => el("div", { class: "method-row" }, el("b", {}, label),
    desc ? el("span", { class: "method-desc" }, desc) : null,
    ...Object.entries(params).map(([k, v]) => el("span", { class: "chip" }, `${k}: ${v === true ? "켬" : v === false ? "끔" : v}`)));
  $("method").replaceChildren(
    ...keys.map((k) => { const m = strat(k).method; return line(`청킹 · ${m.label}`, `${m.source} ${m.name} — ${m.desc}`, m.params); }),
    line("파싱 · Docling", "", state.run.meta.parse ?? {}),
    ...Object.values(state.run.strategies).filter((s) => s.skipped)
      .map((s) => line(`적용 안 됨 · ${s.method.label}`, s.skipped, {})));
}

function renderList() {
  const max = limitOf();
  $("chunk-count").textContent = isResult() ? `${chunks().length}개` : `${label(state.strategy)} · ${chunks().length}개`;  // 결과: 방식은 위 칸에
  const items = chunks().map((c, i) => {
    const chips = c.flags.map((f) => el("span", { class: `chip ${f === "토큰 초과" ? "danger" : "warn"}` }, f));
    chips.unshift(kindTag(c));  // 결과: 덩어리 종류(색) — 실험 결과엔 종류가 없어 null
    const btn = el("button", { type: "button", class: `chunk-item${kindCls(c)}${sentCls(i)}`, "aria-current": String(i === state.chunk),
      onclick: () => pick(state.strategy, i) },
      el("div", { class: "chunk-head" }, el("b", {}, `#${i + 1}`),
        el("span", { class: `bar ${c.tokens > max ? "over" : ""}` }, el("i", { style: { width: `${Math.min(100, (c.tokens / max) * 100)}%` } })),
        `${fmt(c.tokens)} 토큰`),
      c.headings.length ? el("div", { class: "chunk-heading" }, c.headings.at(-1)) : null,
      el("div", { class: "chunk-preview" }, c.text),
      chips.length ? el("div", { class: "chips" }, ...chips) : null);
    return el("li", {}, btn);
  });
  $("chunk-list").replaceChildren(...items);
  $("chunk-list").querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
}

function boxEl(b, cls, title, onclick, tag) {
  const style = { left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` };
  const attrs = { class: `box ${cls}`, style, title, ...(tag ? { "data-tag": tag } : {}) };
  return onclick ? el("button", { type: "button", "aria-label": title, onclick, ...attrs }) : el("div", attrs);
}

// 한 전략의 원본 쪽 그림 + 사각형. 기준 전략은 고른 청크, 다른 전략은 같은 원본을 쓰는 짝 청크를 강조한다.
function canvas(key) {
  const primary = key === state.strategy;
  const page = state.run.pages.find((p) => p.no === state.page);
  const chosen = new Set(primary ? [state.chunk] : chunks()[state.chunk]?.peers?.[key] ?? []);
  const boxes = [];
  for (const u of strat(key).uncovered)
    for (const b of u.boxes.filter((x) => x.page === state.page))
      boxes.push(boxEl(b, u.heading ? "heading" : "missing", `${u.heading ? "제목(메타로만)" : "청크 밖"} · ${labelKo(u.label)} · ${u.text}`,
        null, u.heading ? null : `빠짐 · ${labelKo(u.label)}`));
  const parent = primary && strat(key).parents ? strat(key).parents[chunks()[state.chunk]?.parent] : null;
  for (const b of parent?.boxes.filter((x) => x.page === state.page) ?? [])
    boxes.push(boxEl(b, "parent", `Parent(절) · ${parent.tokens} 토큰`));
  strat(key).chunks.forEach((c, i) => {
    const on = chosen.has(i);
    c.boxes.filter((x) => x.page === state.page).forEach((b, k) => boxes.push(boxEl(b, on ? "selected" : `chunk${kindCls(c)}${sentCls(i)}`,
      `${label(key)} 청크 #${i + 1} · ${c.tokens} 토큰`, () => pick(key, i), on && k === 0 ? `#${i + 1} · ${c.tokens} 토큰` : null)));
  });
  const img = el("img", { src: `${state.exp}${encodeURIComponent(state.runId)}/${page.image}`, alt: `원본 ${state.page}쪽 (${label(key)})` });
  return el("figure", { class: `page-wrap ${primary ? "primary" : ""}` },
    state.compare ? el("figcaption", { class: "page-caption" }, `${label(key)}${primary ? " · 기준" : " · 짝 청크 강조"}`) : null,
    el("div", { class: "page" }, img, ...boxes));
}

function renderPage() {
  const keys = shownKeys();
  const textMode = !state.run.pages.some((p) => p.image);  // 쪽 그림이 없는 형식(Word·HTML·PPT·엑셀) → 글 보기
  const grid = isResult() && state.run.result.tables;  // 표 목록 길(정형 CSV · 큰 엑셀) → 고른 표의 원본 칸
  $("page-label").textContent = grid ? "표 미리보기 · 원본 칸" : textMode ? `글 보기 · 쪽 그림 없는 형식(${state.run.meta.profile?.형식 ?? ""})`
    : `${state.page} / ${state.run.pages.length}쪽`;
  $("prev-page").hidden = $("next-page").hidden = textMode;
  $("pages").replaceChildren(...(grid ? [tableCanvas()] : keys.map(textMode ? textCanvas : canvas)));
  $("pages").querySelector(".primary .selected")?.scrollIntoView({ block: "nearest" });
}

function renderTabs() {
  $("missing-count").textContent = `(${strat().uncovered.filter((u) => !u.heading).length})`;
  if ((isResult() ? ["hist"] : ["quality", "exam"]).includes(state.tab)) state.tab = "detail";  // 결과엔 토큰 분포 없음(2026-12-11)
  const bodies = { detail: isResult() ? resultDetail : renderDetail, exam: renderExam, quality: renderQuality, missing: renderMissing, hist: renderHist };
  for (const [name, render] of Object.entries(bodies)) {
    const body = $(`tab-${name}`);
    body.hidden = name !== state.tab;
    if (!body.hidden) body.replaceChildren(...render().filter(Boolean));
  }
  document.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === state.tab)));
}

document.addEventListener("DOMContentLoaded", init);  // 뒤에 읽히는 result.js 함수까지 준비된 뒤
