// The tracker ships prebuilt. The application passes its existing JSX runtime
// and the dashboard it already loaded, so no second fetch or DOM observer is needed.
const kst = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const formatDate = value => value && Number.isFinite(Date.parse(value))
  ? kst.format(new Date(value)) : "기록 없음";
const count = value => Number.isSafeInteger(value) ? value.toLocaleString("ko-KR") : "—";

export function metricsNote(post) {
  if (!post.metrics_at && !Object.values(post.metrics || {}).some(value => value != null)) {
    return "반응 지표 미수집 · 순위와 평균에서 제외합니다.";
  }
  const stamp = post.metrics_at ? "반응 수집 " + formatDate(post.metrics_at) + " KST" : "반응 수집 시각 미확인";
  const source = post.metrics_source === "FxTwitter" ? "FxTwitter 관측값 · " : "";
  return source + stamp + " · 제공되지 않은 지표는 —로 표시합니다.";
}

export function renderPostSource(jsx, post) {
  const text = new Map([
    ["crosschecked_with_embed", "FxTwitter와 vxTwitter의 작성자·게시물 번호·링크를 제외한 본문을 대조했습니다. X 공식 임베드에 보이는 본문 또는 앞부분도 일치합니다."],
    ["crosschecked", "FxTwitter와 vxTwitter의 작성자·게시물 번호·링크를 제외한 본문을 대조했습니다. X 공식 임베드와의 일치 여부는 확인하지 못했습니다."],
    ["official_embed_text_no_visible_truncation", "X 공식 임베드에서 작성자와 게시물 번호를 확인하고 잘림 표시가 없는 본문을 수집했습니다."],
  ]).get(post.text_source);
  return text ? jsx.jsx("p", {className: "note x-source", children: text}) : null;
}

export function renderCoverage(jsx, data) {
  const s = data.supplemental;
  const h = (tag, className, ...children) => jsx.jsxs(tag, {className, children});
  const latest = s?.latest_post_at || data.posts[0]?.created_at;
  const checked = Date.parse(s?.checked_at);
  // Detect a stopped publisher even when the previous run itself was successful.
  const stale = !Number.isFinite(checked) || Date.now() - checked > 48 * 3600_000;
  const warning = !s ? "공개 원문 수집 기록 없음"
    : s.status === "failed" ? "공개 원문 갱신 실패"
    : s.status === "stale" || stale ? "공개 원문 갱신 지연"
    : s.status === "partial" || s.pending > 0 ? "공개 원문 일부 수집"
    : s.status === "ok" ? "" : "공개 원문 수집 상태 미확인";
  const warnings = Array.isArray(s?.warnings) ? s.warnings.filter(line => typeof line === "string") : [];
  return h("section", "x-coverage",
    h("div", "status-line",
      h("span", "", h("b", "", count(data.counts.total)), "개 게시물 · AI 분석 완료 ",
        h("b", "", count(data.counts.analyzed)), " / ", count(data.counts.analysis_eligible), "개"),
      h("span", "", "최신 게시물 ", h("b", "", formatDate(latest)), " KST")),
    h("div", "x-dates",
      h("span", "", "공개 원문 확인 ", formatDate(s?.checked_at), " KST"),
      h("span", "", "기존 X API 수집 ", formatDate(data.last_success), " KST")),
    h("details", warning || warnings.length ? "x-warning" : "",
      h("summary", "", warning || "공개 원문 수집 내역",
        s?.pending > 0 ? " · 검증 보류 " + count(s.pending) + "건" : "",
        warning ? " · 수집 내역" : ""),
      s && h("p", "", "최근 추가 ", formatDate(s.last_added_at), " KST · 이번에 추가 ",
        count(s.added), "건 · 누적 보완 ", count(s.total), "건"),
      h("p", "", "AI 분석 ", formatDate(data.last_analysis), " KST · 미분석 글과 수집되지 않은 반응 수치는 해당 평균과 순위에서 제외합니다."),
      h("p", "", "게시량은 수집된 글 기준입니다. 본문을 확인하지 못한 후보는 집계에서 제외하며 실제 게시량과 차이가 있을 수 있습니다."),
      warnings.length > 0 && h("p", "x-reasons", warnings.join(" · "))));
}
