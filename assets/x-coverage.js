// The tracker ships prebuilt. The application passes its existing JSX runtime
// and the dashboard it already loaded, so no second fetch or DOM observer is needed.
const kst = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const formatDate = value => value && Number.isFinite(Date.parse(value))
  ? kst.format(new Date(value)) : "기록 없음";
const count = value => Number.isSafeInteger(value) ? value.toLocaleString("ko-KR") : "—";

// The format describes what the author shared, independent of the X reply/quote type.
const formats = new Map([
  ["link_only", "링크 전용"],
  ["video_only", "영상 전용"],
  ["media_only", "첨부 전용"],
]);

export function analysisStatus(post) {
  if (post.kind === "repost") return "repost";
  if (formats.has(post.content_kind)) return post.content_kind;
  if (post.text_review_needed) return "review";
  return post.analysis ? "analyzed" : "pending";
}

export function renderStatusFilter(jsx, selected, setFilter) {
  const options = [
    ["", "본문·분석 상태 전체"], ["analyzed", "분석 완료"], ["pending", "분석 대기"],
    ...formats, ["repost", "리트윗"], ["review", "본문 확인 필요"],
  ];
  return jsx.jsx("select", {
    "aria-label": "본문·분석 상태", value: selected || "",
    onChange: event => setFilter("status", event.target.value),
    children: options.map(([value, title]) => jsx.jsx("option", {value, children: title}, value)),
  });
}

export function analysisNotice(post, detail = false) {
  const key = analysisStatus(post);
  if (key === "repost") return detail
    ? "리트윗에는 대통령 본인의 언어 점수를 부여하지 않습니다." : "언어 분석 제외";
  if (key === "review") return detail
    ? "본문이 확인될 때까지 언어 분석에서 제외합니다." : "언어 분석 제외";
  if (!formats.has(key)) return detail ? "언어 분석을 기다리고 있습니다." : "AI 분석 대기";
  const label = formats.get(key);
  if (!detail) return label + " · 언어 분석 제외";
  return label + " 게시물입니다. 작성자가 남긴 별도 발언이 없어 게시물 수에 포함하고 언어 분석에서는 제외합니다."
    + (post.archived_analysis ? " 과거 분석도 현재 통계에서는 제외합니다." : "");
}

function attachments(post) {
  const candidates = post.media_links?.length ? post.media_links
    : formats.has(post.content_kind) ? post.text?.match(/https?:\/\/[^\s<>]+/gi) : [];
  const urls = new Set();
  for (const value of candidates || []) {
    try {
      const url = new URL(value);
      if (/^https?:$/.test(url.protocol) && !url.username && !url.password) urls.add(url.href);
    } catch { /* Preserve the original post text but never link malformed targets. */ }
  }
  return [...urls];
}

export function hasSharedLink(post) {
  return post.links.length > 0 || attachments(post).length > 0;
}

export function postHeadline(post) {
  const label = formats.get(post.content_kind);
  if (!label) return null;
  const url = attachments(post)[0];
  return label + (url ? " · " + new URL(url).hostname : " 게시물");
}

function renderAttachments(jsx, post) {
  const links = attachments(post).filter(url => !post.links.some(item => item.url === url));
  if (!links.length) return null;
  return jsx.jsx("div", {className: "x-attachments", children: links.map(url =>
    jsx.jsx("a", {
      href: url, target: "_blank", rel: "noreferrer",
      children: (post.content_kind === "video_only" ? "영상 보기" : "첨부 링크") + " · " + new URL(url).hostname + " ↗",
    }, url))});
}

export function metricsNote(post) {
  if (!post.metrics_at && !Object.values(post.metrics || {}).some(value => value != null)) {
    return "반응 지표 미수집 · 순위와 평균에서 제외합니다.";
  }
  const stamp = post.metrics_at ? "반응 수집 " + formatDate(post.metrics_at) + " KST" : "반응 수집 시각 미확인";
  const source = post.metrics_source === "FxTwitter" ? "FxTwitter 관측값 · " : "";
  return source + stamp + " · 제공되지 않은 지표는 —로 표시합니다.";
}

export function renderPostSource(jsx, post) {
  if (formats.has(post.content_kind)) return renderAttachments(jsx, post);
  const text = new Map([
    ["crosschecked_with_embed", "FxTwitter와 vxTwitter의 작성자·게시물 번호·링크를 제외한 본문을 대조했습니다. X 공식 임베드에 보이는 본문 또는 앞부분도 일치합니다."],
    ["crosschecked", "FxTwitter와 vxTwitter의 작성자·게시물 번호·링크를 제외한 본문을 대조했습니다. X 공식 임베드와의 일치 여부는 확인하지 못했습니다."],
    ["official_embed_text_no_visible_truncation", "X 공식 임베드에서 작성자와 게시물 번호를 확인하고 잘림 표시가 없는 본문을 수집했습니다."],
  ]).get(post.text_source);
  return jsx.jsxs(jsx.Fragment, {children: [
    text && jsx.jsx("p", {className: "note x-source", children: text}),
    renderAttachments(jsx, post),
  ]});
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
  const labels = new Map([["repost", "리트윗"], ...formats, ["review", "본문 확인 필요"]]);
  const excluded = new Map(Array.from(labels.keys(), key => [key, 0]));
  for (const post of data.posts) {
    const key = analysisStatus(post);
    if (excluded.has(key)) excluded.set(key, excluded.get(key) + 1);
  }
  const reasons = Array.from(excluded, ([key, n]) =>
    n ? labels.get(key) + " " + count(n) + "건" : "").filter(Boolean);
  return h("section", "x-coverage",
    h("div", "status-line",
      h("span", "", h("b", "", count(data.counts.total)), "개 게시물 · AI 분석 완료 ",
        h("b", "", count(data.counts.analyzed)), " / ", count(data.counts.analysis_eligible), "개"),
      h("span", "", "최신 게시물 ", h("b", "", formatDate(latest)), " KST")),
    reasons.length > 0 && h("div", "x-excluded",
      "게시물 수에 포함하고 언어 분석에서 제외한 글 · ", reasons.join(" · ")),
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
      h("p", "", "검증 보류는 이재명GPT의 원문 확인 후보입니다. 기존 트래커에 이미 수록된 글도 포함할 수 있습니다. 게시량은 수집된 글 기준입니다."),
      warnings.length > 0 && h("p", "x-reasons", warnings.join(" · "))));
}
