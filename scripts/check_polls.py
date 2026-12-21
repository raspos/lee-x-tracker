"""Verify the real ECharts series, source links and drill-down on the local static viewer."""
import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:4312"
DB = json.loads((ROOT / "data/dashboard.json").read_bytes())
AGENCIES = ["한국갤럽", "리얼미터"]


def local(route):
    url = route.request.url
    path = urlsplit(url).path
    if not url.startswith(ORIGIN + "/"):
        return route.abort()
    if path == "/":
        return route.fulfill(path=ROOT / "index.html")
    if path == "/data/dashboard.json":
        return route.fulfill(path=ROOT / "data/dashboard.json")
    if path.startswith("/assets/"):
        target = ROOT / "assets" / Path(path).name
        if target.match("index-*.js"):
            # Expose the chart instance only on this in-memory copy.
            code = target.read_text(encoding="utf-8")
            hook = "h.setOption(pollView({animation:!1,grid:{top:u?64"
            assert code.count(hook) == 1
            return route.fulfill(body=code.replace(hook, "window.__pollChart=h;" + hook),
                                 content_type="text/javascript")
        return route.fulfill(path=target)
    route.abort()


def check_view(page, agencies):
    expect(page.locator(".poll-stat")).to_have_count(len(agencies))
    page.wait_for_function("""n => window.__pollChart && !window.__pollChart.isDisposed() &&
        window.__pollChart.getOption().series.filter(s=>s.yAxisIndex===1).length===n""", arg=len(agencies))
    series = page.evaluate("""() => window.__pollChart.getOption().series
        .filter(s=>s.yAxisIndex===1).map(s=>[s.name,s.data.map(d=>[d.survey?.week_start,d.value[1]])])""")
    assert [name for name, _ in series] == agencies
    bounds = page.evaluate("() => window.__pollChart.getOption().yAxis[1]")
    for name, items in series:
        rows = sorted([r for r in DB["polls"] if r["agency"] == name], key=lambda r: r["week_start"])
        assert all(bounds["min"] <= row["approval"] <= bounds["max"] for row in rows), name
        assert [pair for pair in items if pair[0]] == [[r["week_start"], r["approval"]] for r in rows]
        gaps = sum((date.fromisoformat(b["week_start"]) - date.fromisoformat(a["week_start"])).days > 7
                   for a, b in zip(rows, rows[1:]))
        assert items.count([None, None]) == gaps
        card = page.locator('[data-poll-agency="' + name + '"]')
        expect(card.locator("strong")).to_have_text(str(rows[-1]["approval"]).removesuffix(".0") + "%")
        expect(card).to_contain_text(rows[-1]["published_at"][5:10].replace("-", "."))
    panel = page.locator(".poll-sources")
    panel.locator("summary").click()
    expected = [p for p in DB["polls"] if p["agency"] in agencies and
                p["approval_provenance"] in ("official_report", "commissioner_report")]
    links = panel.locator("a").evaluate_all("nodes => nodes.map(n=>n.href)")
    assert sorted(links) == sorted(p["source_url"] for p in expected)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    panel.locator("summary").click()
    print("PASS", page.viewport_size["width"], agencies, "sources", len(links), flush=True)


def main():
    expect.set_options(timeout=30000)
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Error:
            browser = pw.chromium.launch()
        errors = []
        for width in (360, 390, 1366):
            page = browser.new_page(viewport={"width": width, "height": 900}, timezone_id="Asia/Seoul")
            page.route("**/*", local)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(ORIGIN)
            check_view(page, AGENCIES)
            page.locator(".poll-focus").click()
            page.wait_for_function("window.__pollChart.getOption().series.length === 2")
            counts = page.evaluate("window.__pollChart.getOption().series.map(s => s.data.filter(d=>d.survey).length)")
            end = max(date.fromisoformat(row["week_start"]) for row in DB["polls"])
            assert counts == [sum(p["agency"] == name and date.fromisoformat(p["week_start"]) >= end - timedelta(weeks=9)
                                  for p in DB["polls"]) for name in AGENCIES]
            ticks = page.evaluate("window.__pollChart.getOption().xAxis[0].data")
            assert ticks == [(end - timedelta(weeks=n)).isoformat() for n in reversed(range(10))]
            print("PASS recent survey weeks", counts, ticks[0], ticks[-1], flush=True)
            page.locator(".poll-focus").click()
            page.wait_for_function("window.__pollChart.getOption().series.length > 2")
            page.get_by_role("button", name="일간", exact=True).click()
            toggles = page.locator('[aria-label="지지율 조사기관 선택"]')
            for agency in AGENCIES:
                toggles.get_by_role("button", name=agency, exact=True).click()
                check_view(page, [agency])
            chart = page.locator(".chart").first
            chart.scroll_into_view_if_needed()
            point = page.evaluate("""() => {
                const chart=window.__pollChart, opt=chart.getOption();
                const seriesIndex=opt.series.findIndex(s=>s.name==='리얼미터');
                const value=opt.series[seriesIndex].data.at(-1).value;
                return chart.convertToPixel({seriesIndex},[Date.parse(value[0]),value[1]]);
            }""")
            rect = chart.bounding_box()
            assert 0 < point[0] < rect["width"] and 0 < point[1] < rect["height"]
            page.mouse.click(rect["x"] + point[0], rect["y"] + point[1])
            monday = max(date.fromisoformat(p["week_start"]) for p in DB["polls"] if p["agency"] == "리얼미터")
            expect(page.locator('input[type="date"]').first).to_have_value(monday.isoformat())
            expect(page.locator('input[type="date"]').last).to_have_value((monday + timedelta(days=6)).isoformat())
            print("PASS survey point opens fieldwork week", monday, flush=True)
            page.close()
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
