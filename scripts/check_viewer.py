"""Local Playwright smoke test. Uses in-memory data and blocks all external requests."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:4305"
now = datetime.now(timezone(timedelta(hours=9)))
db = json.loads((ROOT / "data/dashboard.json").read_text(encoding="utf-8"))
base = db["posts"][0]
missing = dict(base, id="1", latest_id="1", edit_ids=["1"], text="원문 검증 테스트",
               created_at=now.isoformat(), metrics=None, metrics_at=None, analysis=None, kind="unknown",
               text_source="crosschecked_with_embed")
measured = dict(missing, id="2", latest_id="2", edit_ids=["2"], text="수집 확인 테스트",
                metrics={"likes": 935}, metrics_at=now.isoformat(), metrics_source="FxTwitter")
db.update(posts=[missing, measured], counts={"total": 2, "analyzed": 0, "analysis_eligible": 2},
          supplemental=dict(status="partial", total=2, pending=7, added=1, warnings=["확인 보류 사유"],
                            checked_at=now.isoformat(), latest_post_at=now.isoformat(),
                            last_added_at=now.isoformat()))
db["last_success"] = "2026-01-01T00:00:00+09:00"


def serve(route):
    url = route.request.url
    path = urlsplit(url).path
    if url.startswith(ORIGIN + "/"):
        if path == "/data/dashboard.json":
            return route.fulfill(json=db)
        if path == "/":
            return route.fulfill(path=ROOT / "index.html")
        if path.startswith("/assets/"):
            return route.fulfill(path=ROOT / "assets" / Path(path).name)
    route.abort()


def main():
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Error:
            browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.route("**/*", serve)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(ORIGIN)
        status = page.locator(".x-coverage")
        expect(status).to_contain_text("검증 보류 7건")
        expect(status).to_contain_text("기존 X API 수집 2026-01-01 00:00 KST")
        expect(status).to_contain_text("최신 게시물 " + now.strftime("%Y-%m-%d %H:%M"))
        status.locator("summary").click()
        expect(status.get_by_text("확인 보류 사유")).to_be_visible()
        page.get_by_role("button", name="게시물", exact=True).click()
        page.get_by_label("전체 유형").select_option("unknown")
        expect(page.locator(".post-list .tag")).to_have_text(["유형 미확인"] * 2)
        expect(page.locator(".post-list")).to_contain_text("AI 분석 대기")
        expect(page.locator(".post-list")).to_contain_text("조회수 —")
        page.locator(".post-list").get_by_text("원문 검증 테스트").click()
        expect(page.get_by_role("dialog")).to_contain_text("반응 지표 미수집")
        expect(page.get_by_role("dialog")).to_contain_text("X 공식 임베드에 보이는")
        page.keyboard.press("Escape")
        page.locator(".post-list").get_by_text("수집 확인 테스트").click()
        expect(page.get_by_role("dialog")).to_contain_text("FxTwitter 관측값")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="랭킹", exact=True).click()
        expect(page.locator(".ranking-board li")).to_have_count(1)
        expect(page.locator(".ranking-board li")).to_contain_text("935")
        page.set_viewport_size({"width": 375, "height": 812})
        db["supplemental"].update(status="failed")
        page.reload()
        expect(status).to_contain_text("공개 원문 갱신 실패")
        db["supplemental"].update(status="ok", warnings=[], pending=0,
                                  checked_at=(now - timedelta(days=3)).isoformat())
        page.reload()
        expect(status).to_contain_text("공개 원문 갱신 지연")
        assert status.evaluate("(el) => el.scrollWidth <= el.clientWidth")
        assert not errors, errors
        browser.close()
        print("Viewer coverage, metrics, ranking and mobile checks passed")


if __name__ == "__main__":
    main()
