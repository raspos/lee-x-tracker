"""Read weekly job approval from the Gallup Korea report index and original HTML."""
import re
from datetime import date, timedelta

from bs4 import BeautifulSoup


BASE = "https://www.gallup.co.kr/gallupdb/"
INDEX = BASE + "report.asp"
ISSUE = r"데일리오피니언제([0-9]+)호"
RATE = r"([0-9]{1,3}(?:\.[0-9]+)?)%"


def _html(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    return BeautifulSoup(text, "html.parser")


def _text(element):
    return "".join(element.get_text().split())


def _one(pattern, text, field):
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1:
        raise ValueError(f"한국갤럽 {field} 누락 또는 중복")
    return matches[0].groups()


def _reports(index):
    rows = _html(index).select(".row span.t02")
    if not rows:
        raise ValueError("한국갤럽 보고서 목록을 찾지 못함")
    seen = set()
    for cell in rows:
        name = _text(cell)
        if not name.startswith("데일리오피니언"):
            continue
        issue, = _one("^" + ISSUE + r"\([0-9]{4}년[0-9]{1,2}월[0-9]주\)", name, "주간 호수")
        link = cell.find("a")
        action = link.get("onclick", "") if link else ""
        serial, = _one(r"^fn_viewContents\('([1-9][0-9]{0,8})'\)", action.strip(), "보고서 번호")
        serial_cell, date_cell = cell.parent.select_one(".t01"), cell.parent.select_one(".t03")
        if not serial_cell or not date_cell or _text(serial_cell) != serial or serial in seen:
            raise ValueError("한국갤럽 게시물 번호 불일치")
        seen.add(serial)
        parts = _one(r"^([0-9]{4})/([0-9]{2})/([0-9]{2})$", _text(date_cell), "게시일")
        yield issue, date(*map(int, parts)), BASE + "reportContent.asp?seqNo=" + serial


def _report(raw, issue, published, url):
    pages = _html(raw).select(".postA")
    if len(pages) != 1:
        raise ValueError("한국갤럽 원문 누락 또는 중복")
    text = _text(pages[0])
    number, = _one("한국갤럽" + ISSUE, text, "원문 호수")
    release = _one(r"(\d{4})년(\d{1,2})월(\d{1,2})일(?:\([월화수목금토일]\))?공개", text, "공개일")
    if number != issue or published != date(*map(int, release)):
        raise ValueError("한국갤럽 목록과 원문의 호수 또는 공개일 불일치")

    year, month, first, next_month, last = _one(
        r"조사기간:(\d{4})년(\d{1,2})월(\d{1,2})일?[~∼](?:(\d{1,2})월)?(\d{1,2})일", text, "조사기간"
    )
    start = date(int(year), int(month), int(first))
    end = date(start.year, int(next_month or month), int(last))
    week = start - timedelta(days=start.weekday())
    if not start <= end < week + timedelta(days=7) or not end <= published <= end + timedelta(days=7):
        raise ValueError("한국갤럽 조사기간과 공개일 불일치")
    sample, = _one(r"조사대상:전국만18세이상(\d{1,3}(?:,\d{3})+|\d+)명", text, "표본")
    sample = sample.replace(",", "")
    margin, = _one(r"표본오차:±" + RATE + r"포인트\(95%신뢰수준\)", text, "표본오차")
    response, = _one("응답률:" + RATE, text, "응답률")
    count, = _one(r"중(\d{1,3}(?:,\d{3})+|\d+)명응답완료", text, "응답자 수")
    if not int(sample) or sample != count.replace(",", ""):
        raise ValueError("한국갤럽 응답자 수 불일치")

    # Both the summary and the result heading must refer to overall presidential
    # performance. Never pick up party support, subgroups or previous weeks.
    quotes = str.maketrans("", "", "‘’“”'\"")
    summary = _one(r"\[대통령직무(?:수행)?평가\]잘하고있다" + RATE + ",잘못하고있다" + RATE,
                   text.translate(quotes), "직무 평가 요약")
    pos, neg = _one("대통령직무수행평가:긍정" + RATE + ",부정" + RATE, text, "직무 평가 결과")
    if (summary != (pos, neg) or float(pos) + float(neg) > 100
            or not 0 < float(response) <= 100 or not 0 < float(margin) <= 100):
        raise ValueError("한국갤럽 원문 수치 불일치")
    return dict(agency="한국갤럽", start_date=start.isoformat(), end_date=end.isoformat(),
                published_at=published.isoformat(), approval=pos, disapproval=neg,
                sample_size=sample, margin=margin, response_rate=response, source_url=url)


def collect(fetch, since, today):
    """Use KST calendar dates, checking only issues listed by the publisher."""
    result = {}
    for issue, published, url in _reports(fetch(INDEX)):
        if not since <= published <= today:
            continue
        row = _report(fetch(url), issue, published, url)
        start = date.fromisoformat(row["start_date"])
        week = start - timedelta(days=start.weekday())
        if week < since:
            continue
        if week in result:
            raise ValueError("한국갤럽 동일 주간 보고서 중복")
        result[week] = row
    return [result[week] for week in sorted(result)]
