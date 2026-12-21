"""Read Realmeter's public weekly releases. Never trust an HTTP feed alone."""
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from math import sqrt
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

# The publisher provides WordPress RSS over plain HTTP. Never follow a link
# from this feed. A separate HTTPS political news report must confirm the poll.
REALMETER = "http://www.realmeter.net/feed/"
NEWS1 = "https://www.news1.kr/api/feeds/google?category_id=1"
ARTICLE = re.compile(r"https://www\.news1\.kr/politics/[a-z-]+/[0-9]{6,10}")
KST = timezone(timedelta(hours=9))
ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
PERCENT = r"([0-9]{1,2}\.[0-9])%(?![Pp포])"
SURVEY = re.compile(
    r"대통령국정수행평가조사는([0-9]{4})년([0-9]{1,2})월([0-9]{1,2})일\(([월화수목금토일])\)부터"
    r"(?:([0-9]{4})년)?(?:([0-9]{1,2})월)?([0-9]{1,2})일\(([월화수목금토일])\)까지[가-힣]{0,8}"
    r"전국(?:만)?18세이상유권자([0-9,]{4,6})명\(총([0-9,]{4,8})명통화시도\)"
    r"이응답을완료," + PERCENT + r"의응답률을나타냈고,표본오차는95%신뢰수준에서±([0-9]\.[0-9])%[Pp]"
)


def _compact(text):
    return re.sub(r"\s+", "", text)


def _items(data, expected):
    # Parse bytes as UTF-8 only. Reject DTDs and all entity declarations.
    if not 0 < len(data) <= 4_000_000 or b"\x00" in data or re.search(br"<!\s*(?:DOCTYPE|ENTITY)", data, re.I):
        raise ValueError("Unsafe or invalid weekly RSS")
    try:
        root = ET.fromstring(data.decode("utf-8-sig"))
    except ET.ParseError as exc:
        raise ValueError("Malformed weekly RSS") from exc
    items = root.findall("channel/item")
    if root.tag != "rss" or expected not in root.findtext("channel/title", "") or not 0 < len(items) <= 150:
        raise ValueError("Unexpected weekly RSS channel")
    return items


def _published(item):
    try:
        pub = parsedate_to_datetime(item.findtext("pubDate", ""))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid release timestamp") from exc
    if not pub.tzinfo:
        raise ValueError("Release time lacks an offset")
    return pub.astimezone(KST)


def _weekly(item):
    title = _compact(item.findtext("title", ""))
    header = re.match(r"\[아시아경제[-·]리얼미터[0-9]+월[0-9]+주차정기조사주간동향\]"
                      r"(?:李|李|이재명|이)대통령국정수행긍정평가" + PERCENT, title)
    body = _compact(BeautifulSoup(item.findtext(ENCODED, ""), "html.parser").get_text())
    scores = re.findall(r"\[이재명대통령국정수행평가\]긍정" + PERCENT +
                        r"(?:\([^()]{1,18}\))?,부정" + PERCENT, body)
    methods = SURVEY.findall(body)
    if not header or len(scores) != 1 or len(methods) != 1 or scores[0][0] != header[1]:
        raise ValueError("Unclear Realmeter presidential weekly release")
    positive, negative = scores[0]
    y, m, d, weekday, y2, m2, d2, weekday2, n, calls, response, margin = methods[0]
    start = date(int(y), int(m), int(d))
    month = int(m2 or m)
    end = date(int(y2) if y2 else int(y) + (month < int(m)), month, int(d2))
    pub = _published(item).date()
    weekdays = "월화수목금토일"
    if not (start < end <= pub <= end + timedelta(days=7)
            and weekdays[start.weekday()] == weekday and weekdays[end.weekday()] == weekday2
            and start.isocalendar()[:2] == end.isocalendar()[:2]):
        raise ValueError("Inconsistent Realmeter fieldwork dates")
    sample, attempted = int(n.replace(",", "")), int(calls.replace(",", ""))
    # These are checks on published values only. Never fill missing fields.
    if not (0 < sample <= attempted and float(positive) + float(negative) <= 100
            and round(100 * sample / attempted, 1) == float(response)
            and round(98 / sqrt(sample), 1) == float(margin)):
        raise ValueError("Inconsistent Realmeter percentages or methodology")
    return dict(agency="리얼미터", start_date=start.isoformat(), end_date=end.isoformat(),
                approval=positive, disapproval=negative, sample_size=str(sample),
                margin=margin, response_rate=response, published_at=pub.isoformat())


def _verify(html, url, pub, poll):
    doc = BeautifulSoup(html.decode("utf-8"), "html.parser")
    link = doc.select_one('link[rel="canonical"]')
    stamp = doc.select_one('meta[property="article:published_time"]')
    if not link or link.get("href") != url or not stamp or datetime.fromisoformat(stamp.get("content", "")) != pub:
        raise ValueError("News1 article identity mismatch")
    start, end = date.fromisoformat(poll["start_date"]), date.fromisoformat(poll["end_date"])
    period = (rf"(?:{start.month}월)?" if start.month == end.month == pub.month else rf"{start.month}월")
    period += rf"{start.day}일?(?:부터|[~∼-])"
    period += rf"(?:{end.month}월)?" if start.month == end.month else rf"{end.month}월"
    period += rf"{end.day}일"
    for caption in doc.select("#articleBodyContent figcaption"):
        text = _compact(caption.get_text()).replace(",", "")
        if "리얼미터" not in text or "아시아경제" not in text or "대통령" not in text:
            continue
        if not re.search(r"(?<![0-9월])" + period + r"(?:까지)?전국(?:만)?18세이상(?:유권자|남녀)?"
                         + poll["sample_size"] + r"명", text):
            continue
        figures = re.findall(r"국정수행(?:지지도|지지율|긍정평가)[가는은이][^%]{0,28}"
                             r"(?:[0-9.]+%(?:포인트|[Pp])[^%]{0,22})?(?<![0-9.])" + PERCENT
                             + r"[^%]{0,32}부정평가[는은가이][^%]{0,12}?(?<![0-9.])" + PERCENT, text)
        if figures:
            if figures != [(poll["approval"], poll["disapproval"])]:
                raise ValueError("Conflicting Realmeter and News1 figures")
            return True
    return False


def collect(fetch, since, today):
    """Return confirmed polls. 'since' is the last recorded fieldwork Monday."""
    reports = _items(fetch(REALMETER), "리얼미터")
    candidates = {}
    found = False
    for item in reports:
        title = _compact(item.findtext("title", ""))
        if not ("아시아경제" in title and "리얼미터" in title and "주간" in title):
            continue
        found = True
        pub = _published(item).date()
        if pub < since or pub > today:
            continue
        row = _weekly(item)
        start = date.fromisoformat(row["start_date"])
        week = start - timedelta(days=start.weekday())
        if week < since:
            continue
        if week in candidates:
            raise ValueError("Duplicate Realmeter week")
        candidates[week] = row
    if not found:
        raise ValueError("Realmeter weekly report missing from RSS")
    if not candidates:
        return []
    news = _items(fetch(NEWS1), "뉴스1")
    articles = []
    for item in news:
        title = _compact(item.findtext("title", ""))
        if "리얼미터" in title and "속보" not in title and re.search(r"지지율|긍정평가|국정수행", title):
            url = item.findtext("link", "")
            if ARTICLE.fullmatch(url):
                articles.append((_published(item), url))
    result = []
    for week, poll in sorted(candidates.items()):
        day = date.fromisoformat(poll["published_at"])
        matches = sorted(set((p, u) for p, u in articles if p.date() == day))
        if not matches and day < today and (week == since or week < max(candidates)):
            # A missing earlier article must not block the next independently verified week.
            # Leave any gap visible and never interpolate.
            if week != since:
                print("Unconfirmed historical release, leaving gap", day)
            continue
        for pub, url in matches[:2]:
            if _verify(fetch(url), url, pub, poll):
                # RSS upload and wire publication are not the commissioning
                # paper's exact release time. Keep just the corroborated date.
                result.append(dict(poll, source_url=url))
                break
        else:
            raise ValueError(f"Cannot independently confirm Realmeter release {day} in News1")
    return result
