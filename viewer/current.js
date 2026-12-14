// 맨 위 한 줄 — 지금 쓰는 청킹 방식(scripts/current.py → export_result.py 가 results/index.json 의 current 로). 모든 탭에서 보인다. 그리기만.
// 핵심만 보이고, 까닭 · 근거는 마우스를 올리면(title). el 은 app.js 에 있다(부를 때 찾는다).
const CURRENT_INDEX = "../experiments/results/index.json";

async function renderCurrent() {
  const box = document.getElementById("current");
  let cur = null;
  try {
    cur = (await (await fetch(CURRENT_INDEX, { cache: "no-cache" })).json()).current;
  } catch (e) {
    console.warn("지금 쓰는 방식을 못 읽음", e);  // 아래에서 안내 글을 보여 줌
  }
  box.replaceChildren();
  if (!cur) {
    box.append(el("p", { class: "muted" }, "지금 쓰는 방식 기록이 없습니다 — uv run python scripts/export_result.py <결과 폴더> 로 다시 만드세요"));
    return;
  }
  const [main, ...rest] = cur.rows;  // 맨 앞 = 기본, 나머지는 때마다(1차 · 최종 Fallback · 옵션 · 글만 · 숫자 표) — 순서는 current.py
  const tip = (r) => `${r.when}: ${r.label} (${r.method}) — ${r.why}`;
  box.title = cur.rows.map(tip).join("\n") + `\n\n${cur.decided} 정함 · 근거 ${cur.source}`;
  box.append(el("span", { class: "current-title" }, "지금 쓰는 기본 방식"),
    el("b", { class: "current-method" }, main.label),
    el("span", { class: "muted" }, rest.map((r) => `${r.when} ${r.label}`).join(" · ")));
}
document.addEventListener("DOMContentLoaded", renderCurrent);
