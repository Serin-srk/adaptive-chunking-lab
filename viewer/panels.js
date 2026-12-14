// 오른쪽 칸의 「청크 상세」(실험)·「청크 밖 요소」·「토큰 분포」 탭 — app.js 의 state·el·fmt·strat·label·shownKeys 를 쓴다(부를 때 찾는다).

function renderMissing() {
  const all = strat().uncovered;
  const list = all.filter((u) => !u.heading);
  return [
    el("p", { class: "note" }, `${isResult() ? "" : `${label(state.strategy)}: `}어느 청크에도 들어가지 않은 원본 요소 ${list.length}개. 제목 ${all.length - list.length}개는 청크 글이 아니라 제목 사다리로만 들어가 따로 셌습니다.`),
    ...list.map((u) => el("button", { type: "button", class: "missing-item", onclick: () => u.boxes[0] && goPage(u.boxes[0].page) },
      el("div", { class: "chips" }, el("span", { class: "chip danger" }, u.layer), el("span", { class: "chip" }, labelKo(u.label)),
        el("span", { class: "chip" }, u.boxes[0] ? `${u.boxes[0].page}쪽` : "위치 없음")),
      el("div", {}, u.text || "(글 없음)"))),
  ];
}

function histogram(key) {
  const st = strat(key).stats;
  const top = Math.max(1, ...st.histogram.map((h) => h.count));
  return [
    el("h3", {}, label(key)),
    el("div", { class: "hist" }, ...st.histogram.map((h) =>
      el("div", { class: `hist-col ${h.over ? "over" : ""}`, title: `${h.from}~${h.to ?? ""} 토큰: ${h.count}개` },
        el("small", {}, h.count), el("i", { style: { height: `${(h.count / top) * 85}%` } }),
        el("small", {}, h.over ? `>${h.from - 1}` : h.from)))),
  ];
}

function renderHist() {
  const keys = shownKeys();
  return [el("p", { class: "note" }, `토큰 수 구간별 청크 개수 · 빨간 막대는 기준(${limitOf()}) 넘는 구간`),
    ...keys.flatMap(histogram)];
}


// 글 보기 — 쪽 그림이 없는 형식에서 원본 요소를 차례대로 보여 주고 청크·부모·빠진 요소를 색으로 표시한다
function textCanvas(key) {
  const primary = key === state.strategy;
  const s = strat(key);
  const chosen = primary ? [state.chunk] : chunks()[state.chunk]?.peers?.[key] ?? [];
  const selRefs = new Set(chosen.flatMap((i) => s.chunks[i]?.refs ?? []));
  const parent = primary && s.parents ? s.parents[chunks()[state.chunk]?.parent] : null;
  const owner = new Map();
  s.chunks.forEach((c, i) => c.refs.forEach((r) => owner.has(r) || owner.set(r, i)));
  const missing = new Set(s.uncovered.filter((u) => !u.heading).map((u) => u.ref));
  const parentText = parent?.text ?? "";
  // 결과 탭: 청크에 안 든 본문 밖 요소(메뉴 · 머리말 · 꼬리말)는 숨기고 개수만 · 꼬리표는 「청크 #n」만
  const plain = isResult(), shown = state.run.elements.filter((e) => !plain || e.layer === "body" || owner.has(e.ref));
  const hidden = state.run.elements.length - shown.length;
  const tag = (e) => (plain ? (owner.has(e.ref) ? `청크 #${owner.get(e.ref) + 1}` : missing.has(e.ref) ? "청크 밖" : "")
    : `${e.label}${e.layer !== "body" ? ` · ${e.layer}` : ""}${owner.has(e.ref) ? ` · 청크 #${owner.get(e.ref) + 1}` : missing.has(e.ref) ? " · 빠짐" : ""}`);
  const groups = [];  // 결과 탭: 이어진 같은 청크 요소는 한 칸으로 · 실험 탭: 요소 하나 = 한 칸
  for (const e of shown) {
    const o = owner.get(e.ref), last = groups.at(-1);
    if (plain && o != null && last?.o === o) last.els.push(e); else groups.push({ o, els: [e] });
  }
  const blocks = groups.map(({ o, els: [e, ...rest] }) => {
    const cls = [selRefs.has(e.ref) ? "selected" : o != null ? `chunk${kindCls(s.chunks[o])}${sentCls(o)}` : "", missing.has(e.ref) ? "missing" : "",
      e.label === "section_header" || e.label === "title" ? "heading" : "",
      parent && e.text && parentText.includes(e.text.slice(0, 40)) ? "parent" : ""].join(" ");
    return el("button", { type: "button", class: `el-block ${cls}`, onclick: () => o != null && pick(key, o) },
      el("small", {}, tag(e)), ...[e, ...rest].map((x) => x.text ? el("span", { class: "el-line" }, x.text) : el("em", { class: "muted" }, "(글 없음)")));
  });
  return el("figure", { class: `page-wrap ${primary ? "primary" : ""}` },
    state.compare ? el("figcaption", { class: "page-caption" }, `${label(key)}${primary ? " · 기준" : " · 짝 청크 강조"}`) : null,
    hidden ? el("p", { class: "note text-note" }, `메뉴 · 머리말 · 꼬리말 같은 본문 밖 요소 ${hidden}개는 숨겼습니다 — 오른쪽 「청크 밖 요소」 탭에서 볼 수 있습니다.`) : null,
    el("div", { class: "text-view" }, ...blocks));
}


// Parent-Child: 자식(검색용)이 속한 부모(답변 문맥) — 크기와 글
function parentDetail(c) {
  const p = strat().parents?.[c.parent];
  if (!p) return [];
  return [el("h3", {}, `Parent(절) · ${fmt(p.tokens)} 토큰 · ${fmt(p.chars)}자 — 찾으면 이 전체를 돌려줌`),
    el("pre", { class: "parent-text" }, p.text)];
}

function renderDetail() {
  const c = chunks()[state.chunk];
  if (!c) return [el("p", { class: "note" }, "청크가 없습니다.")];
  const peers = c.peers?.[other()] ?? [];
  return [
    el("h3", {}, `${label(state.strategy)} 청크 #${state.chunk + 1} · ${fmt(c.tokens)} 토큰`),
    c.flags.length ? el("div", { class: "chips" }, ...c.flags.map((f) => el("span", { class: "chip warn" }, f))) : null,
    el("h3", {}, "제목 사다리"),
    c.headings.length ? el("ol", { class: "ladder" }, ...c.headings.map((h) => el("li", {}, h)))
      : el("p", { class: "note" }, "없음"),
    el("h3", {}, "청크 글"), el("pre", {}, c.text),
    el("h3", {}, "임베딩에 들어가는 글 (제목 + 글)"), el("pre", { class: "mono" }, c.context),
    el("h3", {}, `${label(other())} 에서 같은 원본을 쓰는 청크 ${peers.length}개`),
    peers.length ? el("div", { class: "chips" }, ...peers.map((j) =>
      el("button", { type: "button", class: "chip link", onclick: () => pick(other(), j) }, `#${j + 1}`)))
      : el("p", { class: "note" }, "없음"),
    ...parentDetail(c),
    el("h3", {}, `원본 요소 ${c.labels.length}개`), el("p", { class: "note" }, [...new Set(c.labels)].join(" · ")),
    el("h3", {}, "원본 위치"), el("p", { class: "note" }, [...new Set(c.boxes.map((b) => `${b.page}쪽`))].join(", ") || "없음"),
  ];
}
