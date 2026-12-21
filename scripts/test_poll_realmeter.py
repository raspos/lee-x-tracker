"""Small structural fixtures using confirmed 2026-12-21 poll values."""
from datetime import date
import unittest

if __package__:
    from . import poll_realmeter as rm
else:
    import poll_realmeter as rm


DAY = date(2026, 12, 21)
WEEK = date(2026, 12, 14)
LINK = "https://www.news1.kr/politics/assembly/6393026"
RELEASE = """<item>
<title>[아시아경제-리얼미터 12월 3주 차 정기조사 주간 동향] 李 대통령 국정수행 긍정 평가 29.3%</title>
<pubDate>Mon, 21 Dec 2026 00:39:48 +0000</pubDate>
<link>http://untrusted.invalid/</link>
<content:encoded><![CDATA[
<p>[이재명 대통령 국정수행 평가] 긍정 29.3%(3.9%P↓), <b>부정 68.9%</b></p>
<p>일간 집계와 정당 지지도 31.3%</p>
<p>대통령 국정수행 평가 조사는 2026년 12월 14일(월)부터 12월 18일(금)까지
전국 18세 이상 유권자 2,517명(총 76,028명 통화시도)이 응답을 완료,
3.3%의 응답률을 나타냈고, 표본오차는 95% 신뢰수준에서 ±2.0%P이다.</p>
<p>정당지지도 조사 1,000명, 3.8%의 응답률, 표본오차 ±3.1%P</p>
]]></content:encoded></item>"""
STORY = f"""<item><title>대통령 지지율 29.3% [리얼미터]</title>
<pubDate>Mon, 21 Dec 2026 08:05:30 +0900</pubDate><link>{LINK}</link></item>"""
ARTICLE = f"""<link rel="canonical" href="{LINK}">
<meta property="article:published_time" content="2026-12-21T08:05:30+09:00">
<div id="articleBodyContent"><figure><figcaption>
리얼미터가 아시아경제 의뢰로 지난 14~18일 전국 18세 이상 2517명 조사.
대통령 국정 수행 지지도는 3.9%포인트 내린 29.3%다. 부정 평가는 68.9%다.
</figcaption></figure></div>"""


def rss(name, items):
    return f"""<rss xmlns:content="http://purl.org/rss/1.0/modules/content/">
        <channel><title>{name}</title>{items}</channel></rss>""".encode()


class WeeklyRealmeter(unittest.TestCase):
    def read(self, release=RELEASE, story=STORY, article=ARTICLE, since=WEEK, today=DAY):
        source = {rm.REALMETER: rss("리얼미터", release), rm.NEWS1: rss("뉴스1", story), LINK: article.encode()}
        return rm.collect(source.__getitem__, since, today)

    def test_verified_weekly_only(self):
        self.assertEqual(self.read(), [{
            "agency": "리얼미터", "approval": "29.3", "disapproval": "68.9", "sample_size": "2517",
            "response_rate": "3.3", "margin": "2.0", "start_date": "2026-12-14",
            "end_date": "2026-12-18", "published_at": "2026-12-21", "source_url": LINK,
        }])

    def test_unpublished_or_recorded(self):
        self.assertEqual(self.read(today=date(2026, 12, 20)), [])
        self.assertEqual(self.read(since=DAY), [])
        self.assertEqual(self.read(story=STORY.replace("리얼미터", "다른 조사"), today=date(2026, 12, 22)), [])

    def test_lost_news_feed_does_not_publish_new_poll(self):
        with self.assertRaises(ValueError):
            self.read(since=date(2026, 12, 7), today=date(2026, 12, 22), story=STORY.replace("리얼미터", "기타"))

    def test_reject_unsafe_rss_or_identity(self):
        with self.assertRaises(ValueError):
            rm._items(b'<!DOCTYPE rss SYSTEM "file:///not-allowed"><rss/>', "rss")
        for invalid in [STORY.replace(LINK, "https://www.news1.kr.evil.invalid/politics/assembly/6393026"),
                        STORY.replace("21 Dec", "20 Dec"), STORY.replace("08:05", "09:05")]:
            with self.assertRaises(ValueError):
                self.read(story=invalid)

    def test_reject_conflicts_and_partial_evidence(self):
        for before, after in [("29.3", "39.3"), ("68.9", "58.9"), ("2517", "1000"),
                              ("14~18", "15~18"), ("14~18", "11월14~18"), ("figcaption", "section"),
                              ("아시아경제", "다른기관")]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.read(article=ARTICLE.replace(before, after))

    def test_reject_missing_or_unreliable_methodology(self):
        for before, after in [("3.3%", "3.8%"), ("±2.0", "±3.1"), ("14일(월)", "14일(화)"),
                              ("긍정 29.3", "긍정 33.2"), ("대통령 국정수행 평가 조사는", "정당 조사"),
                              ("정기조사 주간", "일간"), ("긍정 29.3%", "긍정 29.3%P")]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.read(release=RELEASE.replace(before, after))
        with self.assertRaises(ValueError):
            self.read(release=RELEASE + RELEASE)
