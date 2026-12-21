"""Collect only verifiable weekly releases. Recheck the last week, append, never overwrite."""
import argparse
import csv
from datetime import datetime, date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.robotparser import RobotFileParser

from weekly_polls import DATA, LEDGER, KST, read_polls, update

AGENCIES = {"gallup": "한국갤럽", "realmeter": "리얼미터"}
PATHS = {
    "www.gallup.co.kr": r"/gallupdb/(?:report\.asp|reportContent\.asp\?seqNo=\d+)",
    "www.realmeter.net": r"/feed/",
    "www.news1.kr": r"(?:/api/feeds/google\?category_id=1|/politics/[a-z-]+/\d+)",
}
BOT = "databrew"
AGENT = BOT + "/1.0 (+https://databrew.co.kr/contact/)"
FIELDS = ("agency", "start_date", "end_date", "published_at", "approval", "disapproval",
          "sample_size", "margin", "response_rate", "source_url")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class PublicSource:
    def __init__(self):
        self.opener = build_opener(NoRedirect)
        self.cache = {}
        self.rules = {}
        self.last = {}

    def request(self, url, delay=1):
        host = urlsplit(url).netloc
        if host in self.last:
            time.sleep(max(0, self.last[host] + delay - time.monotonic()))
        try:
            with self.opener.open(Request(url, headers={"User-Agent": AGENT}), timeout=22) as r:
                if r.status != 200:
                    raise ValueError("unexpected HTTP response")
                body = r.read(4_000_001)
                kind = ("rss" if b"<rss" in body[:1024].lower() else
                        "html" if b"<html" in body[:2048].lower() else "other")
                print(host, r.status, r.headers.get_content_type(), len(body), kind)
                if not body or len(body) > 4_000_000:
                    raise ValueError("missing or oversized response")
                return body
        except (URLError, TimeoutError) as exc:
            cause = getattr(exc, "reason", exc)
            print(host, "HTTP" if isinstance(exc, HTTPError) else "connection",
                  getattr(exc, "code", None), type(cause).__name__, getattr(cause, "errno", None),
                  getattr(cause, "verify_message", ""))
            raise
        finally:
            self.last[host] = time.monotonic()

    def __call__(self, url):
        if url in self.cache:
            return self.cache[url]
        parts = urlsplit(url)
        host = parts.netloc
        route = parts.path + ("?" + parts.query if parts.query else "")
        # The plain public RSS is never sufficient without the independent HTTPS report.
        scheme = "http://" if host == "www.realmeter.net" else "https://"
        if (host not in PATHS or url != scheme + host + route
                or not re.fullmatch(PATHS[host], route)):
            raise ValueError("unexpected publication endpoint")
        if host not in self.rules:
            rules = RobotFileParser()
            try:
                data = self.request(scheme + host + "/robots.txt").decode("utf-8-sig", "replace")
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                data = ""
            rules.parse(data.splitlines())
            self.rules[host] = rules
        rules = self.rules[host]
        if not rules.can_fetch(BOT, url):
            raise ValueError("automated access disallowed")
        delay = max(1, rules.crawl_delay(BOT) or 0)
        rate = rules.request_rate(BOT)
        if rate and rate.requests:
            delay = max(delay, rate.seconds / rate.requests)
        if len(self.cache) >= 16:
            raise ValueError("publication request limit reached")
        self.cache[url] = self.request(url, delay)
        return self.cache[url]


def collect(name, fetch, since, today):
    if name == "gallup":
        from poll_gallup import collect as load
    else:
        from poll_realmeter import collect as load
    return load(fetch, since, today)


def verified_release(name, fetch, since, today):
    """Only the repository owner can dispatch the local collector's public evidence."""
    if (os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("GITHUB_REPOSITORY") != "raspos/lee-x-tracker"
            or os.environ.get("GITHUB_ACTOR") != "raspos"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"):
        raise ValueError("not an owner dispatch")
    raw = os.environ["VERIFIED_ROWS"]
    if len(raw) > 2500:
        raise ValueError("payload too large")
    items = json.loads(raw)
    if not isinstance(items, list) or not 1 <= len(items) <= 2:
        raise ValueError("invalid weekly submission")
    for row in items:
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise ValueError("unexpected columns")
        if not all(isinstance(v, str) for v in row.values()):
            raise ValueError("unexpected field types")
        url = (r"https://www\.gallup\.co\.kr/gallupdb/reportContent\.asp\?seqNo=[0-9]+"
               if name == "gallup" else r"https://www\.news1\.kr/politics/[a-z-]+/[0-9]{6,10}")
        if (not re.fullmatch(url, row["source_url"]) or row["agency"] != AGENCIES[name]
                or not re.fullmatch(r"\d{4}-\d\d-\d\d", row["published_at"])):
            raise ValueError("invalid source or publication date")
        start, end, pub = (date.fromisoformat(row[k]) for k in ("start_date", "end_date", "published_at"))
        if not (since <= start < end <= pub <= min(today, end + timedelta(days=7))):
            raise ValueError("invalid release period")
    return items


def serialize(base, rows):
    from io import StringIO
    out = StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    writer.writerows(rows)
    return base + (b"" if base.endswith(b"\n") else b"\n") + out.getvalue().encode("utf-8")


def refresh(agency, fetch, now, ledger=LEDGER, data=DATA, apply=False, loader=collect):
    before = ledger.read_bytes()
    snapshot = data.read_bytes()
    db = json.loads(snapshot)
    current = read_polls(ledger)
    if update(db, current) != db:
        raise ValueError("ledger and dashboard disagree before refresh")
    valid = [v for v in current if v["agency"] == AGENCIES[agency]]
    since = date.fromisoformat(max(v["week_start"] for v in valid))
    incoming = loader(agency, fetch, since, now.date())
    if not isinstance(incoming, list):
        raise ValueError("unexpected source result")
    for row in incoming:
        if (set(row) != set(FIELDS) or row["agency"] != AGENCIES[agency]
                or not all(isinstance(v, str) and v.strip() == v and v for v in row.values())
                or not all(re.fullmatch(r"\d+(?:\.\d+)?", row[k]) for k in FIELDS[4:9])
                or not re.fullmatch(r"\d{4}-\d\d-\d\d(?:T\d\d:\d\d:\d\d\+09:00)?", row["published_at"])):
            raise ValueError("unexpected weekly report fields")
        release = datetime.fromisoformat(row["published_at"])
        if release.replace(tzinfo=KST) > now or float(row["response_rate"]) <= 0 or float(row["margin"]) <= 0:
            raise ValueError("unreleased or incomplete poll")
    with tempfile.TemporaryDirectory() as folder:
        candidate = Path(folder) / ledger.name
        candidate.write_bytes(serialize((",".join(FIELDS) + "\n").encode(), incoming))
        parsed = read_polls(candidate)
        known = {v["week_start"]: v for v in valid}
        additions = []
        for row, poll in sorted(zip(incoming, parsed), key=lambda pair: pair[1]["week_start"]):
            week = poll["week_start"]
            if date.fromisoformat(week) < since:
                raise ValueError("attempt to revise an earlier week")
            if week in known:
                prior = known[week]
                # A second publication of the same poll can have a different link and time.
                if (any(prior[k] != poll[k] for k in FIELDS if k not in ("published_at", "source_url"))
                        or prior["published_at"][:10] != poll["published_at"][:10]
                        or (prior["source_url"] == poll["source_url"] and prior["published_at"] != poll["published_at"])):
                    raise ValueError("published record changed, manual review required " + week)
            else:
                additions.append(row)
        content = serialize(before, additions) if additions else before
        candidate.write_bytes(content)
        verified = read_polls(candidate)
        result = update(db, verified)
        if (len(result["polls"]) != len(db["polls"]) + len(additions)
                or update(result, verified) != result):
            raise ValueError("non-additive or unstable weekly update")
        if apply and additions:
            if before != ledger.read_bytes() or snapshot != data.read_bytes():
                raise ValueError("files changed during verification")
            data_tmp = data.with_suffix(".next.json")
            ledger_tmp = ledger.with_suffix(".next.csv")
            data_tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            ledger_tmp.write_bytes(content)
            ledger_tmp.replace(ledger)
            data_tmp.replace(data)
    return additions, parsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agency", choices=[*AGENCIES, "all"], default="all")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    submitted = bool(os.environ.get("VERIFIED_ROWS"))
    if submitted and args.agency == "all":
        raise SystemExit("select one publication")
    errors = []
    for name, label in AGENCIES.items():
        if args.agency not in (name, "all"):
            continue
        fetch = PublicSource()
        try:
            added, parsed = refresh(name, fetch, datetime.now(KST), apply=args.apply,
                                    loader=verified_release if submitted else collect)
            summary = f"{label} · 원문 대조 {len(parsed)}건 · 추가 {len(added)}건"
            if not added:
                summary += " · 신규 발표 대기"
            for poll in parsed:
                print(label, poll["week_start"], poll["approval"], poll["published_at"], poll["source_url"])
        except Exception as exc:
            errors.append(name)
            message = str(exc).splitlines()[0][:180] if isinstance(exc, (ValueError, HTTPError)) and str(exc) else type(exc).__name__
            summary = f"{label} · 자동 반영 보류 · {message}"
        for url, body in fetch.cache.items():
            print("source", url, sha256(body).hexdigest())
        print(summary)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
                print("- " + summary, file=out)
    if errors:
        raise SystemExit("Review failed sources: " + ", ".join(errors))


if __name__ == "__main__":
    main()
