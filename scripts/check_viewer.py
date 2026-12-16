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
               text_source="crosschecked_with_embed", content_kind="text", media_links=[],
               text_review_needed=False, links=[])
measured = dict(missing, id="2", latest_id="2", edit_ids=["2"], text="수집 확인 테스트",
                metrics={"likes": 935}, metrics_at=now.isoformat(), metrics_source="FxTwitter")


def attachment(pid, kind, **fields):
    return dict(missing, id=pid, latest_id=pid, edit_ids=[pid], kind="original",
                content_kind=kind, **fields)


link = attachment("3", "link_only", text="https://t.co/example", archived_analysis={"summary": "과거 해석"})
video = attachment("4", "video_only", text="<1111.mp4>", media_links=["https://youtu.be/abc", "javascript:bad()"])
media = attachment("5", "media_only", text="", media_links=[])
repost = dict(missing, id="6", latest_id="6", edit_ids=["6"], kind="repost", text="RT")
review = dict(missing, id="7", latest_id="7", edit_ids=["7"], kind="reply", text_review_needed=True)
db.update(posts=[missing, measured, link, video, media, repost, review],
          counts={"total": 7, "analyzed": 0, "analysis_eligible": 2},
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
        expect(status).to_contain_text("7개 게시물 · AI 분석 완료 0 / 2개")
        for label in ("리트윗", "링크 전용", "영상 전용", "첨부 전용", "본문 확인 필요"):
            expect(status).to_contain_text(label + " 1건")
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
        page.get_by_label("전체 유형").select_option("")
        scope = page.get_by_label("본문·분석 상태")
        scope.select_option("pending")
        cards = page.locator(".post-list .post-card")
        expect(cards).to_have_count(2)
        page.set_viewport_size({"width": 375, "height": 812})
        for kind, label in (("video_only", "영상 전용"), ("link_only", "링크 전용"),
                            ("media_only", "첨부 전용"), ("repost", "리트윗"), ("review", "본문 확인 필요")):
            scope.select_option(kind)
            expect(cards).to_have_count(1)
            expect(cards).to_contain_text(label)
            expect(cards).not_to_contain_text("분석 대기")
            expect(cards.locator(".scores")).to_have_count(0)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            cards.locator(".post-text").click()
            detail = page.get_by_role("dialog")
            expect(detail).not_to_contain_text("기다리고 있습니다")
            expect(detail).not_to_contain_text("아직 수집하지 못했습니다")
            expect(detail).not_to_contain_text("과거 해석")
            if kind not in ("repost", "review"):
                expect(detail).to_contain_text("언어 분석에서는 제외")
            if kind == "video_only":
                links = detail.locator(".x-attachments a")
                expect(links).to_have_count(1)
                expect(links).to_have_attribute("href", "https://youtu.be/abc")
            page.keyboard.press("Escape")
        scope.select_option("")
        page.get_by_label("외부 링크 공유").check()
        expect(cards).to_have_count(2)
        page.get_by_label("외부 링크 공유").uncheck()
        page.set_viewport_size({"width": 1366, "height": 900})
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
