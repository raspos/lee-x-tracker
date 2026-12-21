"""Validate and merge published weekly presidential approval into the static dashboard."""
import argparse
import csv
import json
import re
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "dashboard.json"
LEDGER = ROOT / "data" / "weekly_polls.csv"
KST = timezone(timedelta(hours=9))
SOURCES = {
    "한국갤럽": ("www.gallup.co.kr", "한국갤럽 데일리 오피니언", "official_report"),
    "리얼미터": ("www.asiae.co.kr", "아시아경제 의뢰 · 리얼미터 주간 조사", "commissioner_report"),
}


def read_polls(path=LEDGER):
    keys, links = set(), set()
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for number, row in enumerate(csv.DictReader(stream), start=2):
            agency = row["agency"]
            host, name, provenance = SOURCES[agency]
            link = urlsplit(row["source_url"])
            start = date.fromisoformat(row["start_date"])
            end = date.fromisoformat(row["end_date"])
            week = start - timedelta(days=start.weekday())
            key = agency, week
            published = datetime.fromisoformat(row["published_at"])
            date_only = len(row["published_at"]) == 10
            if agency == "리얼미터" and re.fullmatch(r"https://www\.news1\.kr/politics/[a-z-]+/\d+", row["source_url"]):
                host, name, provenance = "www.news1.kr", "리얼미터 주간 발표 · 뉴스1 대조", "crosschecked_report"
            if (key in keys or row["source_url"] in links or link.scheme != "https" or link.netloc != host
                    or (not date_only and published.utcoffset() != timedelta(hours=9))
                    or published.date() < end
                    or not start <= end < week + timedelta(days=7)):
                raise ValueError(f"{path}:{number} invalid source, duplicate or date")
            keys.add(key)
            links.add(row["source_url"])
            values = {k: float(row[k]) for k in ("approval", "disapproval", "response_rate", "margin")}
            sample = int(row["sample_size"])
            if (sample <= 0 or not all(0 <= n <= 100 for n in values.values())
                    or values["approval"] + values["disapproval"] > 100):
                raise ValueError(f"{path}:{number} invalid weekly poll")
            rows.append(dict(
                agency=agency, start_date=start.isoformat(), end_date=end.isoformat(),
                week_start=week.isoformat(), published_at=row["published_at"],
                source_url=row["source_url"], source_note=name, source_file=path.name,
                source_sheet="", source_row=number, published_estimate=None, period_estimated=0,
                approval_provenance=provenance, sample_size=sample, **values,
            ))
    return rows


def attach_approval(posts, polls):
    """For post details and filters use publication time, never fieldwork week."""
    by_agency = {}
    for poll in polls:
        agency = poll["agency"]
        if agency in SOURCES and poll.get("published_at"):
            when = datetime.fromisoformat(poll["published_at"])
            # A dated report with no release time is safe to use from the next KST day.
            if len(poll["published_at"]) == 10:
                when = when.replace(tzinfo=KST) + timedelta(days=1)
            by_agency.setdefault(agency, []).append((when, poll["approval"]))
    if not by_agency:
        return posts
    for values in by_agency.values():
        values.sort(key=lambda pair: pair[0])
    result = []
    for post in posts:
        at = datetime.fromisoformat(post["created_at"])
        approval = dict(post.get("approval", {}))
        for agency, values in by_agency.items():
            pos = bisect_right(values, at, key=lambda pair: pair[0])
            if pos:
                approval[agency] = values[pos - 1][1]
        result.append({**post, "approval": approval} if approval != post.get("approval", {}) else post)
    return result


def update(db, verified):
    def key(row):
        return row["agency"], row["week_start"]

    existing = {key(p): p for p in db["polls"]}
    if len(existing) != len(db["polls"]):
        raise ValueError("duplicate agency and week in dashboard")
    for poll in verified:
        current = existing.get(key(poll))
        if current and current["approval"] != poll["approval"]:
            raise ValueError(f"review conflicting approval figures for {key(poll)}")
        existing[key(poll)] = poll
    polls = sorted(existing.values(), key=lambda row: (row["week_start"], row["agency"]))
    return {**db, "polls": polls, "posts": attach_approval(db["posts"], polls)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="save verified rows and post links")
    args = parser.parse_args()
    before = DATA.read_bytes()
    db = json.loads(before)
    rows = read_polls()
    new = update(db, rows)
    for agency in SOURCES:
        surveys = [p for p in new["polls"] if p["agency"] == agency]
        print(agency, len(surveys), surveys[-1]["week_start"], surveys[-1]["approval"])
    print("Changed post approvals", sum(a != b for a, b in zip(db["posts"], new["posts"])))
    if db == new:
        return
    if not args.apply:
        raise SystemExit("Dashboard needs an update. Review the sources before using --apply.")
    if before != DATA.read_bytes():
        raise SystemExit("Dashboard changed during verification.")
    temp = DATA.with_suffix(".polls.tmp")
    temp.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    temp.replace(DATA)


if __name__ == "__main__":
    main()
