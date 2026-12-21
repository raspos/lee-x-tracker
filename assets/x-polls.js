// The chart uses fieldwork weeks. Post detail uses the separately recorded publication time.
const DAY = 86400000;
const agencies = ["한국갤럽", "리얼미터"];
const date = iso => iso.slice(0, 10).replaceAll("-", ".");
const range = row => date(row.start_date) + "–" + date(row.end_date).slice(row.start_date.slice(0, 4) === row.end_date.slice(0, 4) ? 5 : 0);

export function weeklyPoints(polls, agency) {
  const points = [];
  let previous;
  for (const row of polls.filter(p => p.agency === agency).sort((a, b) => a.week_start.localeCompare(b.week_start))) {
    const stamp = row.week_start + "T12:00:00+09:00";
    if (previous && Date.parse(stamp) - previous > 7 * DAY) {
      // ECharts connects adjacent rows across non-survey weeks unless given a null.
      points.push({value: [new Date(previous + 7 * DAY).toISOString(), null]});
    }
    points.push({value: [stamp, row.approval], survey: row,
      symbol: row.approval_provenance === "provided_reconstructed" ? "emptyCircle" : "circle"});
    previous = Date.parse(stamp);
  }
  return points;
}

export function renderPollSummary(jsx, polls, selected) {
  const cards = agencies.filter(name => selected === "전체" || selected === name).map(name => {
    const [last, prior] = polls.filter(p => p.agency === name).sort((a,b) => b.week_start.localeCompare(a.week_start));
    if (!last) return null;
    const delta = prior && Date.parse(last.week_start) - Date.parse(prior.week_start) === 7 * DAY
      ? Math.round((last.approval - prior.approval) * 10) / 10 : null;
    return jsx.jsxs("div", {className: "poll-stat", "data-poll-agency": name, children: [
      jsx.jsxs("div", {children: [
        jsx.jsx("span", {className: "poll-name", children: name}),
        jsx.jsx("strong", {children: last.approval + "%"}),
        delta != null && jsx.jsx("span", {className: "poll-delta",
          children: delta === 0 ? "전주와 동일" : "전주 대비 " + (delta > 0 ? "+" : "−") + Math.abs(delta) + "%p"})
      ]}),
      jsx.jsxs("div", {className: "poll-dates", children: [
        jsx.jsx("span", {children: range(last) + " 조사" + (last.period_estimated ? " (추정)" : "")}),
        last.published_at && jsx.jsx("span", {children: date(last.published_at).slice(5) + " 발표"})
      ]})
    ]}, name);
  });
  return jsx.jsx("div", {className: "poll-stats", "aria-live": "polite", children: cards});
}

export function renderPollSources(jsx, polls, selected) {
  const rows = polls.filter(p => (selected === "전체" || p.agency === selected) &&
    (p.approval_provenance === "official_report" || p.approval_provenance === "commissioner_report"))
    .sort((a, b) => b.published_at.localeCompare(a.published_at));
  if (!rows.length) return null;
  return jsx.jsxs("details", {className: "poll-sources", children: [
    jsx.jsx("summary", {children: "조사 원문과 방법 보기 · " + rows.length + "회"}),
    jsx.jsx("p", {children: "그래프는 조사 주의 월요일에 주간 긍정률을 표시합니다. 점을 누르면 해당 주의 게시물이 열립니다. 조사값이 없는 주는 선을 끊었습니다."}),
    jsx.jsx("p", {children: "전국 만 18세 이상 대상 · 95% 신뢰수준. 한국갤럽은 자체 전화면접, 리얼미터는 아시아경제 의뢰 무선 자동응답 조사로, 조사 방식과 문항에 차이가 있습니다."}),
    jsx.jsx("p", {children: "게시물 상세와 지지율 필터에는 게시 당시 발표된 값을 씁니다. 발표 시각이 확인되지 않는 조사는 발표 다음 날부터 반영합니다."}),
    jsx.jsx("div", {className: "poll-list", tabIndex: 0, role: "region", "aria-label": "주간 지지율 조사 원문", children: rows.map(row =>
      jsx.jsxs("div", {className: "poll-row", "data-poll-week": row.week_start, children: [
        jsx.jsxs("div", {children: [
          jsx.jsxs("b", {children: [row.agency, " ", row.approval, "%"]}),
          jsx.jsx("span", {children: "부정 " + row.disapproval + "%"}),
          jsx.jsx("span", {children: date(row.published_at) + " 발표"})
        ]}),
        jsx.jsxs("span", {children: [range(row), " 조사 · ", row.sample_size.toLocaleString("ko-KR"),
          "명 · 표본오차 ±", row.margin.toFixed(1), "%p · 응답률 ", row.response_rate.toFixed(1), "%"]}),
        /^https:\/\/www\.(?:gallup\.co\.kr\/|asiae\.co\.kr\/|news1\.kr\/politics\/[a-z-]+\/\d+$)/.test(row.source_url) &&
          jsx.jsx("a", {href: row.source_url, target: "_blank", rel: "noopener noreferrer",
            "aria-label": row.source_note + " " + date(row.published_at) + " 원문",
            children: row.agency === "한국갤럽" ? "갤럽 원문 ↗" :
              row.source_url.startsWith("https://www.news1.kr/") ? "뉴스1 대조 기사 ↗" : "아시아경제 원문 ↗"})
      ]}, row.agency + row.week_start)
    )})
  ]});
}

// Use a common time window and scale even when switching between the two surveys.
export function pollView(options, polls, focused) {
  if (!polls.length) return options;
  if (!focused) {
    // Keep the usual scale, extending it only when a weekly point would be clipped.
    const axis = options.yAxis[1];
    const rates = polls.map(p => p.approval).filter(Number.isFinite);
    if (!rates.length) return options;
    const min = Math.max(0, Math.min(axis.min, Math.floor((Math.min(...rates) - 1) / 10) * 10));
    const max = Math.min(100, Math.max(axis.max, Math.ceil((Math.max(...rates) + 1) / 10) * 10));
    // The post-volume trend (z=5) must not intercept clicks on a survey marker.
    const series = options.series.map(s => s.yAxisIndex === 1 ? {...s, z: 6} : s);
    return {...options, series, yAxis: [options.yAxis[0], {...axis, min, max}]};
  }
  const end = Math.max(...polls.map(p => Date.parse(p.week_start)));
  const start = end - 9 * 7 * DAY;
  const values = polls.filter(p => Date.parse(p.week_start) >= start).map(p => p.approval);
  const min = Math.max(0, Math.floor((Math.min(...values) - 1) / 5) * 5);
  const max = Math.min(100, Math.ceil((Math.max(...values) + 1) / 5) * 5);
  const weeks = Array.from({length: 10}, (_, i) => new Date(start + i * 7 * DAY).toISOString().slice(0, 10));
  const series = options.series.filter(s => s.yAxisIndex === 1).map(s => {
    const rows = new Map(s.data.filter(d => d.survey).map(d => [d.survey.week_start, d]));
    return {...s, symbolSize: 8, itemStyle: {...s.itemStyle, borderWidth: 1.5, borderColor: "#fff"},
      data: weeks.map(week => {
        const point = rows.get(week);
        return {...point, value: [week, point?.survey.approval ?? null]};
      })
    };
  });
  return {
    ...options, series, dataZoom: [],
    legend: {...options.legend, data: series.map(s => s.name)},
    grid: {...options.grid, top: 52, bottom: 34, left: 34, right: 20},
    xAxis: {type: "category", data: weeks, boundaryGap: true, axisTick: {alignWithLabel: true},
      axisLabel: {...options.xAxis.axisLabel, showMinLabel: true, showMaxLabel: true,
        interval: options.xAxis.splitNumber === 3 ? 2 : "auto",
        formatter: week => week.slice(5).replace("-", ".")}},
    yAxis: [{type: "value", show: false}, {...options.yAxis[1], position: "left", min, max,
      interval: max - min <= 10 ? 2 : 5, splitLine: {show: true, lineStyle: {color: "#eef1f4"}}}]
  };
}

export function renderPollToggle(jsx, focused, setFocused) {
  return jsx.jsx("button", {type: "button", className: "poll-focus", "aria-pressed": focused,
    onClick: () => setFocused(!focused),
    children: focused ? "전체 기간과 게시량 보기" : "최근 10주 지지율만 확대"});
}
