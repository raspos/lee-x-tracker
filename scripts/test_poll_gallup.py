import unittest
from datetime import date

if __package__:
    from .poll_gallup import BASE, INDEX, collect
else:
    from poll_gallup import BASE, INDEX, collect


# Reduced markup, not a copy of a publisher's page.
ROW = """<div class="row">
<span class="t01">1677</span>
<span class="t02"><a onclick="fn_viewContents('1677'); return false;">
데일리 오피니언 제687호(2026년 12월 3주)</a></span>
<span class="t03">2026/12/18 </span></div>"""
ARTICLE = """<div class="postA">
2026년 12월 18일(금) 공개
<u>한국갤럽 데일리 오피니언 제687호</u>
조사기간: 2026년 12월 15~17일
조사대상: 전국 만 18세 이상 1,004명
표본오차: ±3.1%포인트(95% 신뢰수준)
접촉률: 39.4%
응답률: 12.0%(총통화 8,371명 중 1,004명 응답 완료)
<p>[대통령 직무 평가] '잘하고 있다' 31%, '잘못하고 있다' 61%</p>
<p>정당 지지도 32%, 33%</p>
<b>대통령 직무 수행 평가: 긍정 31%, 부정 61%</b></div>"""
URL = BASE + "reportContent.asp?seqNo=1677"
MONDAY = date(2026, 12, 14)
FRIDAY = date(2026, 12, 18)


class GallupTest(unittest.TestCase):
    def test_weekly_source_and_dates(self):
        fetch = {INDEX: ROW.encode("cp949"), URL: ARTICLE.encode("cp949")}.get
        self.assertEqual(collect(fetch, MONDAY, FRIDAY), [
            dict(agency="한국갤럽", start_date="2026-12-15", end_date="2026-12-17",
                 published_at="2026-12-18", approval="31", disapproval="61",
                 sample_size="1004", margin="3.1", response_rate="12.0", source_url=URL)
        ])

    def test_no_report_during_break_or_before_release(self):
        fetch = {INDEX: ROW.encode()}.__getitem__
        self.assertEqual(collect(fetch, MONDAY, date(2026, 12, 17)), [])
        self.assertEqual(collect(fetch, date(2026, 12, 21), date(2027, 1, 1)), [])
        other = ROW.replace("데일리 오피니언", "다른 조사")
        self.assertEqual(collect({INDEX: other.encode()}.__getitem__, MONDAY, FRIDAY), [])

    def test_malformed_listing_or_wrong_article(self):
        for index in ("<html></html>", ROW.replace("('1677')", "('1678')"),
                      ROW.replace("('1677')", "('../url')"), ROW + ROW):
            with self.subTest(index=index), self.assertRaises(ValueError):
                collect({INDEX: index.encode(), URL: ARTICLE.encode()}.__getitem__, MONDAY, FRIDAY)

    def test_unverified_or_conflicting_data(self):
        for old, new in [("긍정 31%", "긍정 35%"), ("부정 61%", "부정 60%"),
                         ("687호", "686호"), ("18일", "17일"), ("15~17일", "15~19일"),
                         ("1,004명 응답", "1,000명 응답"), ("응답률", "접촉률"),
                         ("12.0%", "120.0%"), ("대통령 직무 평가", "정당 지지도")]:
            with self.subTest(field=old), self.assertRaises(ValueError):
                fetch = {INDEX: ROW.encode(), URL: ARTICLE.replace(old, new).encode()}.__getitem__
                collect(fetch, MONDAY, FRIDAY)
