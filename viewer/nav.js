// 문서 목록 — 위 막대의 「문서」 단추로 왼쪽에 여는 칸: 위에 검색, 아래에 폴더 나무(원본이 든 data/raw 아래 폴더).
// 글자를 치면 이름·폴더에 그 글자가 든 문서만 평평하게 보여 준다. el 은 app.js 에 있다(부를 때 찾는다).
const folderOf = (r) => (r.source ?? "").split("/").slice(0, -1).join("/") || "기타";
const pretty = (s) => s.replaceAll("_", " ").replaceAll("/", " / ");
const byName = ([a], [b]) => a.localeCompare(b, "ko");

function navTree(runs) {
  const root = { kids: {}, docs: [] };
  for (const r of runs) {
    let node = root;
    for (const part of folderOf(r).split("/")) node = node.kids[part] ??= { kids: {}, docs: [] };
    node.docs.push(r);
  }
  return root;
}

const countDocs = (n) => n.docs.length + Object.values(n.kids).reduce((s, k) => s + countDocs(k), 0);
const holds = (n, id) => n.docs.some((d) => d.id === id) || Object.values(n.kids).some((k) => holds(k, id));

function docButton(r, current, onPick, path) {
  const here = r.id === current;
  return el("button", { type: "button", class: here ? "nav-doc current" : "nav-doc", title: r.source,
    "aria-current": String(here), onclick: () => onPick(r.id) }, r.name, path ? el("small", {}, pretty(path)) : null);
}

function folderNode(name, node, current, onPick) {
  return el("details", holds(node, current) ? { class: "nav-folder", open: "" } : { class: "nav-folder" },
    el("summary", {}, pretty(name), el("span", { class: "muted" }, ` · ${countDocs(node)}`)),
    ...Object.entries(node.kids).sort(byName).map(([k, v]) => folderNode(k, v, current, onPick)),
    ...node.docs.map((r) => docButton(r, current, onPick)));
}

function renderNav(runs, current, query, onPick) {
  const q = query.trim().toLowerCase();
  if (!q) return Object.entries(navTree(runs).kids).sort(byName).map(([k, v]) => folderNode(k, v, current, onPick));
  const hits = runs.filter((r) => `${r.name} ${r.source}`.toLowerCase().includes(q));
  return hits.length ? hits.map((r) => docButton(r, current, onPick, folderOf(r)))
    : [el("p", { class: "note" }, "맞는 문서가 없습니다.")];
}

// 칸 열기·닫기 — $ · state · openRun 은 app.js 에 있다. 칸은 위 막대 바로 아래에서 시작한다(막대 높이가 줄바꿈으로 변해서 잰다).
function setNav(open) {
  $("docnav").hidden = !open;
  $("nav-toggle").setAttribute("aria-expanded", String(open));
  if (!open) return;
  $("docnav").style.top = `${document.querySelector(".topbar").getBoundingClientRect().bottom}px`;
  renderNavList();
  $("nav-search").focus();
}

function renderNavList() {
  $("nav-list").replaceChildren(...renderNav(state.runs, state.runId, $("nav-search").value,
    (id) => { setNav(false); openRun(id).then(renderView); }));  // 순위표를 보던 중이면 순위표도 그 문서로
}
