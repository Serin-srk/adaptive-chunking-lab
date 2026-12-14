// 결과 탭 — 파이프라인이 실제로 처리한 문서 하나. 위에서 아래로: 한눈에(한 문장 + 칸 넷) → 원본 위 청크(세 칸) → 자세히(접힘).
// 값은 scripts/export_result.py 가 experiments/results/<이름>/run.json 에 넣는다(여기선 그리기만 · 글은 textContent).
// 원본 위 그리기 · 청크 목록 · 쪽 넘김은 app.js 를 같이 쓴다. el · $ · state · fmt · chunks · renderTabs 는 app.js 에 있다.
const KINDS = [["text", "본문"], ["heading", "제목"], ["table", "표"], ["clause", "조항"], ["figure", "그림"],
  ["formula", "수식"], ["list", "목록"], ["mixed", "복합"]];
const STATUS = { "통과": "ok", "검증 완료": "ok", "경고": "warn", "후보": "warn", "실패": "bad" };  // 나머지(값 · 해당 없음 · 확인 불가)는 흐림
// 덩어리 종류마다 어떻게 잘랐나 — scripts/chunk_rules.py 규칙(장부 K11 ~ K19 · F3)을 사람 말로. 근거표 내부 기록
const HOW = {
  K11: { text: "같은 절의 문단을 256토큰까지 한 묶음으로 모으고, 검색용으로는 128토큰 안팎으로 나눴습니다(문장이 길면 묶음 그대로).",
    heading: "제목은 바로 아래 문단 묶음 앞에 붙이고, 64토큰이 넘는 긴 제목만 따로 두었습니다." },
  K12: "조(제n조) 하나를 한 묶음으로 두고, 검색용으로는 항(① ②) 경계에서 256토큰 이하로 나누며 조 제목을 다시 붙였습니다.",
  K13: "목록 항목 중간에서 끊지 않고, 항목 경계에서 256토큰 묶음 · 128토큰 조각으로 나눴습니다.",
  K14: "표 하나를 한 묶음으로 두고, 512토큰 이하면 통째로, 넘으면 몇 행씩 나누면서 조각마다 머리 행 · 표 제목을 다시 붙였습니다.",
  K15: "그림 설명과 캡션을 갈라 놓지 않고 한 조각에 넣었습니다(384토큰이 넘으면 256토큰씩).",
  K16: "수식을 앞 문단 · 뒤 설명과 함께 384토큰까지 한 조각에 넣었습니다.",
  K17: "조항 안에 표 · 그림 · 수식이 섞인 부분 — 1024토큰 이하면 한 묶음으로 두고, 안쪽은 종류마다 제 규칙대로 잘랐습니다.",
  K19: "자른 뒤 검사에서 문제가 나와, 이 묶음만 한 단계 작게 다시 잘랐습니다.",
  F3: "다시 잘라도 검사를 못 넘겨, 이 묶음만 256토큰씩 일정하게 잘랐습니다.",
  C1: "표를 자르지 않고, 표마다 시트 · 열 이름 · 단위 · 행 이름을 적은 「표 카드」 하나를 만들었습니다. 질문이 이 카드를 찾으면 원본 표를 판다스로 열어 맞는 칸을 셀 주소와 함께 넘깁니다.",
};
const METHOD_KO = { "adaptive@v1": "적응형 — 본문 · 표 · 조항처럼 내용에 맞춰 나눕니다", "layered@128": "두 층 — 구조 묶음 + 128토큰 검색 조각",
  "fixed@256": "고정 256 — 256토큰씩 일정하게", table: "표 목록 — 자르지 않고 표 카드 + 판다스 조회" };
const RULE_KO = { "검증 완료": ["검증된 규칙", "따로 시험해 손해가 없음을 확인한 규칙"],
  "후보": ["시험 중인 규칙", "적응형 전체로는 확인됐지만 이 규칙만 따로는 아직 확인 전"] };

const isResult = () => state.view === "result";
const LABEL_KO = { page_header: "쪽 머리말", page_footer: "쪽 꼬리말", paragraph: "문단", picture: "그림", text: "글", title: "제목",
  section_header: "제목", caption: "캡션", footnote: "각주", table: "표", list_item: "목록", formula: "수식" };  // Docling 요소 이름 → 쉬운 말(2026-12-11)
const labelKo = (l) => LABEL_KO[l] ?? l;
const kindCls = (c) => (c?.kind ? ` k-${c.kind}` : "");
const kindTag = (c) => (c.kind ? el("span", { class: `chip kind k-${c.kind}` }, c.kind_ko) : null);
const statusKo = (s) => (s === "후보" ? "시험 중" : s);  // 장부 상태 「후보」 → 쉬운 말(값은 그대로)
const statusChip = (s, text = statusKo(s)) => (s ? el("span", { class: `chip st-${STATUS[s] ?? "muted"}` }, text) : null);

// 결과 ↔ 실험 청킹은 읽는 폴더가 달라 바꿀 때 다시 읽는다
async function switchView(v) {
  const path = v === "result" ? RESULTS : EXP;
  state.view = v;
  if (path !== state.exp) return loadSet(path);
  renderView();
}

const QTYPE = { text: "글", multi: "여러 곳", table: "표", figure: "그림", scan: "스캔" };
const pct1 = (v) => (v == null ? "—" : `${Math.round(v * 1000) / 10}%`);  // 소수 한 자리(kpis.js 의 pct 는 정수)

// 고른 질문이 넘긴 조각 — 청크 목록 · 원본 위에 「넘김」 표시(app.js 가 부름)
function sentCls(i) {
  const q = isResult() && state.tab === "exam" && state.run.result.search?.exam?.per[state.q ?? 0];
  return q && q.hits.some((h) => h.pieces.includes(i)) ? " sent" : "";
}

// 오른쪽 칸 탭을 열고 작업대로 내려감 — 한눈에 칸의 「보기」 단추
const openTab = (tab) => () => {
  state.tab = tab;
  renderList(); renderPage(); renderTabs();
  document.querySelector(".workspace").scrollIntoView({ block: "start" });
};

const FORMAT_KO = { pdf: "PDF", docx: "워드", pptx: "파워포인트", xlsx: "엑셀", html: "웹 페이지", csv: "CSV", text: "글 파일",
  md: "마크다운", tiff: "그림(TIFF)", png: "그림(PNG)", jpg: "그림(JPG)" };  // 확장자 → 처음 보는 사람 말(2026-12-11)
const formatKo = (f) => FORMAT_KO[f] ?? String(f ?? "").toUpperCase();
const pagesKo = (f, n) => (!n ? "" : f === "pptx" ? `슬라이드 ${fmt(n)}장짜리 ` : f === "xlsx" ? `시트 ${fmt(n)}개짜리 ` : `${fmt(n)}쪽짜리 `);
const linkTo = (text, tab) => el("button", { type: "button", class: "link", onclick: openTab(tab) }, `${text} ▸`);

// 이 문서에 실제로 쓴 방식 — 맨 위 줄(지금 쓰는 기본 방식)과 같으면 「기본」
function methodLine(k) {
  const name = (METHOD_KO[k.method] ?? k.method_label ?? k.method ?? "—").split(" — ")[0];
  if (k.method === "table") return "이 파일은 표 단위로 찾습니다(자르지 않음)";
  if (k.fallback) return `이 문서에 적용한 방식: ${name}(기본 방식이 맞지 않아 바꿈 — ${k.chain.join(" · ")})`;
  return `이 문서에 적용한 방식: ${k.method === state.index?.current?.rows?.[0]?.method ? `기본(${name})` : name}`;
}

function scoreLink(x) {
  if (!x) return el("span", {}, "검색 시험 안 함(시험지 없음)");
  const s = x.summary;
  return linkTo(`질문 ${fmt(s.judged)}개 중 ${fmt(Math.round(s.full * s.judged))}개에서 답의 근거를 모두 찾음`, "exam");
}

function qualityLink(q) {  // 확인 못 한 항목은 「문제 없음」에 묻지 않음(Codex 지적 — R15 · R18)
  if (!Object.values(q).some(Boolean)) return el("span", {}, "품질 점검 안 함(표 목록)");
  const parts = [["실패", "실패"], ["경고", "경고"], ["확인 불가", "확인 못 한 항목"]].filter(([key]) => q[key]).map(([key, ko]) => `${ko} ${fmt(q[key])}개`);
  return linkTo(parts.length ? `품질 점검 — ${parts.join(" · ")}` : "품질 점검 — 실패 · 경고 없음", "quality");
}

function renderSummary() {
  const k = state.run.result.cards;
  const what = k.method === "table"
    ? [`${formatKo(k.format)} 파일에서 표 `, el("b", {}, fmt(k.chunks)), "개를 찾아 자르지 않고 「표 카드」로 남겼습니다."]
    : [`${pagesKo(k.format, k.pages)}${k.language && k.language !== "모름" ? `${k.language} ` : ""}${formatKo(k.format)} 문서를 청크 `, el("b", {}, fmt(k.chunks)), "개로 나눴습니다."];
  $("result-summary").replaceChildren(
    el("p", { class: "lead" }, ...what),
    el("p", { class: "method-line" }, methodLine(k)),
    el("p", { class: "status-line" }, scoreLink(state.run.result.search?.exam), qualityLink(k.quality),
      el("span", {}, aiState(k)),
      k.without_ai ? el("span", { class: "warn-text" }, `AI 없이 처리 ${fmt(k.without_ai)}곳`) : null));
}

// AI 칸 — 답을 받았나(실패만 했으면 「씀」이 아님) · 앱 답 기다림 · 값 모르는 모델은 「비용 모름」(R4 #12)
const cost = (usd) => (usd == null ? "비용 모름" : `$${usd}`);
function aiState(k) {
  if (!k.ai.length) return "AI 안 씀";
  if (k.used ?? 1) return `AI 씀 · ${cost(k.usd)}`;  // 옛 결과(used 없음)는 전처럼
  return k.waiting ? `AI 앱 답 기다림 ${fmt(k.waiting)}곳` : "AI 답 못 받음";
}

// 「자세히」 — 단추로 펴고 접음(기본 닫힘)
function flowStep(s, i) {
  return el("li", { class: "flow-step" },
    el("div", { class: "flow-head" }, el("span", { class: "flow-no" }, String(i + 1)), el("b", {}, s.title),
      s.rule ? statusChip(s.status, `${s.rule} · ${statusKo(s.status) ?? "—"}`) : null),
    el("p", { class: "flow-saw" }, el("span", { class: "muted" }, "본 것 "), s.saw),
    el("p", { class: "flow-chose" }, el("span", { class: "muted" }, "고른 것 "), s.chose),
    s.why ? el("p", { class: "note" }, s.why) : null);
}

function scoreBar(label, v, cls = "") {
  return el("div", { class: `score-row ${cls}` }, el("span", { class: "score-label" }, label),
    el("span", { class: "bar score-bar" }, el("i", { style: { width: `${(v ?? 0) * 100}%` } })), el("b", {}, pct1(v)));
}

function renderScore(x) {
  if (!x) return [el("p", { class: "note" }, "이 문서는 시험지가 없어 정확도를 알 수 없습니다 — 정확도는 시험지(질문 + 정답 근거)가 있는 문서만 측정합니다.")];
  const s = x.summary, missed = Object.entries(s.missed).map(([t, n]) => `${QTYPE[t] ?? t} ${n}`).join(" · ");
  return [
    el("p", { class: "note" }, `잣대: 엄격 완전 근거(넘긴 ${fmt(state.run.result.search.budget)}토큰 안에 필요한 근거 전부) · 정답 근거가 든 묶음이 5위 안 ${pct1(s.hit5)} · 평균 순위 점수(MRR) ${pct1(s.mrr5)}`),
    missed ? el("p", { class: "note warn-text" }, `놓친 질문: ${missed}`) : null,
    s.hint ? el("p", { class: "note warn-text" }, s.hint) : null,
    el("h3", {}, "같은 원본을 시험용으로 읽은 본에서 측정한 세 방식(참고)"),
    ...x.compare.map((c) => scoreBar(c.label, c.score, c.method === "adaptive@v1" ? "now" : "")),
    el("p", { class: "note" }, `위 칸의 정확도는 이 화면의 청크(AI 를 ${state.run.result.cards.ai.length ? "켜고" : "끄고"} 처리)로 측정한 값 · 막대는 AI 로 읽은 시험용 본에서 측정한 값(A7 · 탐색) — 읽은 글이 달라 같지 않을 수 있음`),
  ];
}

function moreParts() {
  const r = state.run.result, sr = r.search;
  return [
    ["kinds", "내용 종류별 청크 수", () => [el("div", { class: "chips" }, ...KINDS.filter(([, ko]) => r.cards.kinds[ko])
      .map(([key, ko]) => el("span", { class: `chip kind k-${key}` }, `${ko} ${r.cards.kinds[ko]}`)))]],
    r.cards.ai.length ? ["ai", `AI 사용 — ${cost(r.cards.usd)}`, () => [el("ul", { class: "plain" }, ...r.cards.ai.map((a) =>
      el("li", {}, `${a.role} · ${a.model} · 요청 ${fmt((a.calls ?? 0) + (a.cached ?? 0))}번${a.cached ? `(저장된 답 ${fmt(a.cached)})` : ""}${a.without ? ` · AI 없이 처리 ${fmt(a.without)}곳` : ""}`)))]] : null,
    ["flow", "처리 단계 — 단계마다 본 것과 고른 것", () => [el("ol", { class: "flow" }, ...r.flow.map(flowStep)), ...renderSteps()]],
    ["rules", "내용 종류마다 쓴 규칙 · 크기(토큰)", () => [
      el("p", { class: "note" }, "검증 완료 = 따로 측정해 확인 · 시험 중 = 아직 따로 확인 안 함 · 크기 숫자는 따로 측정한 값이 아니라 가정"),
      r.rules.length ? el("ol", { class: "steps rule-grid" }, ...r.rules.map(ruleRow)) : el("p", { class: "note" }, "내용 종류별 규칙 없음 — 이 방식은 문서를 한 규칙으로 자름")]],
    ["retriever", "검색은 어떻게 하나 — 리트리버", () => [el("ol", { class: "plain retr" }, ...sr.retriever.map((t) => el("li", {}, t))),
      el("dl", { class: "facts" }, ...fact("넓히기", sr.widen), ...fact("모델", sr.model))]],
    ["score", "정확도 자세히 — 세 방식 비교", () => renderScore(sr.exam)],
    ["tech", "파일 · 버전", () => [el("dl", { class: "facts" }, ...fact("원본", state.run.meta.source), ...fact("Docling", state.run.meta.docling ?? "—"),
      ...fact("결과 폴더", r.folder))]],
    r.changes?.length ? ["changes", `AI 가 고친 글 — 고치기 전 · 후 (${fmt(r.changes_total)}곳)`, () => [
      r.changes_total > r.changes.length ? el("p", { class: "note" }, `앞 ${fmt(r.changes.length)}곳만 보임 — 전부는 결과 폴더의 changes.jsonl`) : null,
      el("ol", { class: "plain changes" }, ...r.changes.map((c) => el("li", {}, el("span", { class: "muted" }, [c.step, c.page && `${c.page}쪽`].filter(Boolean).join(" · ")),
        el("div", {}, `전: ${c.before}`), el("div", {}, `후: ${c.after}`))))]] : null,
  ].filter(Boolean);
}

function renderMore() {
  state.more ??= new Set();
  $("result-more").replaceChildren(el("h2", { class: "more-title" }, "처리 세부 정보"), ...moreParts().map(([key, title, body]) => {
    const open = state.more.has(key);
    const head = el("button", { type: "button", class: "more-head", "aria-expanded": String(open),
      onclick: () => { state.more[open ? "delete" : "add"](key); renderMore(); } }, `${open ? "▾" : "▸"} ${title}`);
    return el("div", { class: "more" }, head, open ? el("div", { class: "more-body" }, ...body().filter(Boolean)) : null);
  }));
}

function renderResultCards() {
  const r = state.run.result;
  renderSummary();
  renderMore();
  $("kind-legend").replaceChildren(
    ...KINDS.filter(([, ko]) => r.cards.kinds[ko]).map(([key, ko]) => el("li", {}, el("i", { class: `sw k-${key}` }), ko)),
    el("li", {}, el("i", { class: "sw sw-selected" }), "고른 청크"), el("li", {}, el("i", { class: "sw sw-sent" }), "질문에 넘긴 조각"),
    el("li", {}, el("i", { class: "sw sw-missing" }), "청크 밖 요소"));
  $("run-meta").textContent = `${state.run.meta.source} · docling ${state.run.meta.docling ?? "—"} · 결과 폴더 ${r.folder}`;
}

function askRow(p, i) {
  const on = i === (state.q ?? 0);
  const btn = el("button", { type: "button", class: "ask", "aria-current": String(on), onclick: () => pickQuestion(i) },
    el("span", { class: `chip ${p.full ? "st-ok" : p.full === false ? "st-bad" : "st-muted"}` }, p.full ? "맞음" : p.full === false ? "놓침" : "판정 불가"),
    el("span", { class: "chip" }, QTYPE[p.type] ?? p.type ?? "—"), el("span", { class: "ask-q" }, p.question));
  if (!on) return el("li", {}, btn);
  return el("li", {}, btn, el("div", { class: "ask-body" },
    el("dl", { class: "facts" }, ...fact("정답", p.answer ?? "—"), ...fact("정답 근거", p.quote ?? "—"),
      ...fact("근거 든 묶음", p.rank ? `${p.rank}위` : "넘긴 묶음에 없음"), ...fact("넘긴 글", `${fmt(p.tokens)} 토큰`)),
    el("h3", {}, "넘긴 묶음 — 누르면 그 청크로"),
    el("ol", { class: "plain" }, ...p.hits.map((h, n) => el("li", {},
      el("button", { type: "button", class: "link", onclick: () => pick(state.strategy, h.pieces[0]) },
        `${n + 1}위 · 점수 ${h.score} · ${fmt(h.tokens)} 토큰 · 청크 ${h.pieces.map((x) => `#${x + 1}`).join(" ")}`))))));
}

function pickQuestion(i) {
  state.q = i;
  const first = state.run.result.search.exam.per[i].hits[0]?.pieces[0];
  if (first != null) return pick(state.strategy, first);
  renderList(); renderPage(); renderTabs();
}

function renderExam() {
  const x = state.run.result.search?.exam;
  if (!x) return [el("p", { class: "note" }, "시험지가 없는 문서입니다.")];
  return [el("p", { class: "note" }, `시험지 ${x.sheet} · 질문을 누르면 넘긴 조각이 목록 · 원본에 「넘김」으로 표시됩니다.`),
    el("ol", { class: "asks" }, ...x.per.map(askRow))];
}

function fact(name, ...value) {
  return [el("dt", {}, name), el("dd", {}, ...value)];
}

// 이 청크를 어떻게 잘랐나 — 사람 말(HOW) · 모르는 규칙이면 장부 설명 · 덩어리 규칙이 없는 방식이면 한 규칙
function howCut(c) {
  const h = HOW[c.rule];
  if (h) return typeof h === "string" ? h : h[c.kind] ?? h.text;
  return state.run.result.rules.find((r) => r.rule === c.rule)?.what ?? "문서 전체를 한 규칙으로 잘랐습니다.";
}

function resultDetail() {
  const c = chunks()[state.chunk];
  if (!c) return [el("p", { class: "note" }, "청크가 없습니다.")];
  const [ko, why] = RULE_KO[c.rule_status] ?? [];
  return [
    el("div", { class: "detail-head" }, el("b", {}, `${c.rule === "C1" ? "표 카드" : "청크"} #${state.chunk + 1}`), kindTag(c), el("span", { class: "muted" }, `${fmt(c.tokens)} 토큰`)),
    c.flags.length ? el("div", { class: "chips" }, ...c.flags.map((f) => el("span", { class: "chip warn" }, f))) : null,
    el("p", { class: "how" }, c.kind && c.rule !== "C1" ? `「${c.kind_ko}」${c.kind === "table" ? "로" : "으로"} 보고 잘랐습니다. ` : "", howCut(c)),  // 받침 없는 종류는 「표」뿐
    ko ? el("p", { class: "note" }, statusChip(c.rule_status, ko), ` ${why}`) : null,
    el("h3", {}, "원본 어디에 있나"),
    el("p", {}, c.headings.length ? c.headings.join(" › ") : "제목 없는 자리"),
    el("h3", {}, "검색에 쓰는 글"), el("pre", {}, c.text),
    c.send && c.send !== c.text ? el("h3", {}, "찾으면 넘기는 글 — 앞뒤까지 넓힘") : null,
    c.send && c.send !== c.text ? el("pre", { class: "send-text" }, c.send) : null,
    el("h3", { class: "muted" }, "기술 정보"),
    el("dl", { class: "facts tech" },
      ...fact("규칙", c.rule ?? "—"),
      ...fact("구조 묶음", c.unit != null ? `#${c.unit + 1} · ${c.unit_size ? `${c.unit_size} 토큰까지` : "크기 제한 없음"}` : "—"),
      ...fact("검색 조각", c.piece_size ? `${c.piece_size} 토큰까지` : "—"),
      ...fact("원본 요소", `${c.labels.length}개 · ${[...new Set(c.labels)].join(" · ") || "없음"}`),
      ...c.loc.flatMap((l) => fact("위치", l))),
  ];
}

function stepRow(s) {
  return el("li", { class: `step ${s.did ? "did" : "skip"}` },
    el("span", { class: "step-mark", "aria-label": s.did ? "해당" : "해당 없음" }, s.did ? "✓" : "–"),
    el("div", { class: "step-body" }, el("div", { class: "step-title" }, el("b", {}, s.step), s.rule ? statusChip(s.status, `${s.rule}${s.status ? ` · ${statusKo(s.status)}` : ""}`) : null),
      s.what ? el("p", { class: "note" }, s.what) : null));
}

function ruleRow(r) {
  const key = KINDS.find(([, ko]) => ko === r.kind)?.[0];
  const size = [r.unit ? `단위 ${r.unit}` : "단위 통째", r.piece ? `조각 ${r.piece}` : null].filter(Boolean).join(" · ");
  return el("li", { class: "rule-row" },
    el("div", { class: "step-title" }, el("span", { class: `chip kind${key ? ` k-${key}` : ""}` }, `${r.kind} ${r.count}`),
      el("b", {}, size), statusChip(r.status, `${r.rule} · ${statusKo(r.status) ?? "—"}`)),
    r.what ? el("p", { class: "note" }, r.what) : null);
}

function renderSteps() {
  const r = state.run.result, re = r.cards.rechunk;
  const fixed = Object.entries(re.fixed ?? {}).map(([how, n]) => `${how === "블록 Fallback(고정 256)" ? "고정 256 으로 대체" : how} ${n}`).join(" · ");  // block_check 이름 → 쉬운 말
  return [
    el("h3", {}, "읽기 · 고르기 — ✓ 이 형식에 해당하는 단계 · – 해당 없음"), el("ol", { class: "steps" }, ...r.steps.map(stepRow)),
    el("h3", {}, "자른 뒤 검사 · 다시 자르기"),
    el("p", { class: "note" }, re.units == null ? "블록 검사 기록 없음"
      : `검사한 구조 단위 ${fmt(re.units)}개 중 문제 ${fmt(re.failed_units ?? 0)}개${fixed ? ` → ${fixed}` : ""}`),
    r.read_check.length ? el("h3", {}, "읽기 점검 경고") : null,
    r.read_check.length ? el("ul", { class: "plain warn-text" }, ...r.read_check.map((w) => el("li", {}, w))) : null,
  ];
}

function renderQuality() {
  if (!state.run.result.quality.length) return [el("p", { class: "note" }, "점검 기록이 없습니다 — 자르지 않은 표 목록은 청크 점검 10항목을 하지 않습니다.")];
  return [el("p", { class: "note" }, "문서 하나를 자른 뒤 무료로 대 본 10항목 — 문제가 있는 항목부터"),
    el("ol", { class: "steps" }, ...state.run.result.quality.map((q) => el("li", { class: "rule-row" },
      el("div", { class: "step-title" }, statusChip(q.status) ?? el("span", { class: "chip st-muted" }, "—"), el("b", {}, q.name)),
      q.notes.length ? el("ul", { class: "plain note" }, ...q.notes.slice(0, 8).map((n) => el("li", {}, n))) : null)))];
}

// 표 목록 길 — 가운데 칸: 고른 표 카드의 원본 칸(머리 줄 + 앞 데이터 줄 · 엑셀 줄 번호 · 열 글자). 값은 export_table.preview
function tableCanvas() {
  const g = state.run.result.tables[state.chunk];
  if (!g) return el("p", { class: "note" }, "표가 없습니다.");
  const row = (r, cls) => el("tr", { class: cls }, el("th", { scope: "row" }, String(r.no)), ...r.cells.map((v) => el("td", {}, v)));
  const more = [g.more_rows ? `아래로 ${fmt(g.more_rows)}줄 더` : null, g.more_cols ? `오른쪽으로 ${fmt(g.more_cols)}열 더` : null].filter(Boolean).join(" · ");
  return el("figure", { class: "page-wrap primary grid-wrap" },
    el("figcaption", { class: "note" }, `${chunks()[state.chunk].headings[0]} — 원본 칸 그대로(분홍 = 머리 줄)`),
    el("div", { class: "grid-scroll" }, el("table", { class: "grid" },
      el("thead", {}, el("tr", {}, el("th", {}, ""), ...g.cols.map((c) => el("th", { scope: "col" }, c)))),
      el("tbody", {}, ...g.head.map((r) => row(r, "grid-head")), ...g.rows.map((r) => row(r))))),
    more ? el("p", { class: "note" }, `${more} — 질문이 오면 판다스로 표 전체에서 찾습니다`) : null);
}
