// 요약 칸 — 값은 run.json 에 이미 계산돼 있다(scripts/metrics.py). 여기서는 고르고 모양만 낸다.
const pct = (v) => (v == null ? "—" : `${(v * 100).toFixed(0)}%`);

function cards(key) {
  const s = strat(key), st = s.stats, q = s.quality, cv = s.coverage, m = state.run.meta;
  // 길이 제한 없는 방식의 크기별 초과는 board.py 가 센 값(index.rows)을 찾아 쓴다
  const row = m.sizes && !s.method.size
    ? state.index.rows.find((r) => r.run === state.runId && r.strategy === key && r.size === state.size) : null;
  const over = row ? row.over : st.over;
  const list = [
    { label: "청크 수", value: fmt(st.count),
      sub: s.unlocated ? `⚠ 원본 위치 못 찾은 청크 ${s.unlocated}개` : (state.run.pages.length ? `${state.run.pages.length}쪽 문서` : `${m.profile?.형식 ?? ""} 문서 · 쪽 없음`), mod: s.unlocated ? "alert" : "" },
    { label: "청크 크기", value: `${fmt(q.mean_chars)}자`, sub: `평균 ${fmt(st.mean)}토큰 · 최대 ${fmt(st.max)}토큰`,
      title: `글자는 공백 제외 · 최대 ${fmt(q.max_chars)}자` },
    { label: "목표 크기 초과", value: fmt(over),
      sub: s.method.size ? `목표 ${s.method.size} 토큰` : m.sizes ? `길이 제한 없음 · 목표 ${state.size} 토큰 기준` : `한도 ${m.max_tokens} 토큰`,
      mod: over || s.over_model ? "alert" : "",
      title: s.over_model == null ? "" : `모델 입력 한도(${fmt(m.model_limit)} 토큰, 특수 토큰 포함) 넘는 청크 ${s.over_model}개` },
    { label: "문장 끊김", value: pct(q.break_ratio), sub: "문장 중간에서 끝난 청크 (낮을수록 좋음)" },
    { label: "부풀림(중복)", value: pct(q.inflation), sub: "원본보다 늘어난 내용 (낮을수록 좋음)",
      title: "겹침·표 머리 반복·「행, 열 = 값」 표 때문에 같은 내용이 여러 번 들어간 몫. 서식 기호는 안 셈" },
    { label: "제목 포함", value: pct(q.heading_ratio), sub: "임베딩 글에 소속 제목이 있는 청크 (높을수록 좋음)" },
    { label: "처리 시간", value: `${(m.convert_sec + s.chunk_sec).toFixed(1)}초`, sub: `변환 ${m.convert_sec}초 + 청킹 ${s.chunk_sec}초` },
    { label: "파싱 반영률", value: cv.ratio == null ? "—" : `${(cv.ratio * 100).toFixed(1)}%`,
      sub: m.ocr_warn ? `⚠ 글 약 ${Math.round(m.ocr_share * 100)}%가 글자 인식(OCR) — 내용 정확도는 따로 확인`
        : "모든 방식이 거의 같음 — 파싱 단계에서 빠진 글",
      mod: m.ocr_warn ? "alert" : "",
      title: `빠진 글자 ${fmt(cv.missing_chars)}자 · 요소 ${cv.missing_items}개\nPDF 글자층 ${fmt(m.pdf_chars)}자 · Docling 추출 ${fmt(m.docling_chars)}자 (공백 제외, 대략 비교)` },
  ];
  if (s.parent_stats) list.splice(2, 0, { label: "Parent(절) 크기", value: `${fmt(s.parent_stats.mean)}토큰`,
    sub: `Parent ${s.parent_stats.count}개 · 최대 ${fmt(s.parent_stats.max)}토큰 (답변 때 AI 가 읽는 양)` });
  return list;
}

function kpi({ label, value, sub, mod = "", title = "" }) {
  return el("div", { class: `kpi ${mod}`, title },
    el("div", { class: "kpi-label" }, label), el("div", { class: "kpi-value" }, value),
    el("div", { class: "kpi-sub" }, sub));
}

function renderKpis() {
  const nm = state.run.not_measured;
  const pending = { label: "비용 · 정확도", value: "측정 전", sub: `${nm.cost.short} · ${nm.accuracy.short}`, mod: "pending",
    title: `${nm.cost.detail}\n${nm.accuracy.detail}` };
  let shown = cards(state.strategy);
  if (state.compare) {
    const other = Object.fromEntries(cards(state.other).map((c) => [c.label, c]));
    shown = shown.map((a) => {
      const b = other[a.label];
      if (!b) return a;
      return { ...a, value: `${a.value} · ${b.value}`, sub: a.sub === b.sub ? a.sub : `${label(state.strategy)} · ${label(state.other)}`,
        mod: a.mod || b.mod, title: `${label(state.strategy)}: ${a.sub}\n${label(state.other)}: ${b.sub}` };
    });
  }
  $("kpis").classList.toggle("pair", state.compare);
  $("kpis").replaceChildren(...[...shown, pending].map(kpi));
}
