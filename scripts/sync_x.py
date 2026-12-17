"""Merge the LeeGPT verified public X feed into the static viewer's dashboard."""
import argparse
import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .review_x import content_kind, counts, eligible
    from .weekly_polls import attach_approval
else:
    from review_x import content_kind, counts, eligible
    from weekly_polls import attach_approval

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "data/dashboard.json"
FEED = "https://leegpt.databrew.co.kr/data/x_posts.json"
HANDLE = "Jaemyung_Lee"
KST = timezone(timedelta(hours=9))
METRICS = ("views", "likes", "reposts", "replies", "quotes", "bookmarks")
VERIFIED = ("official_embed_text_no_visible_truncation", "crosschecked_with_embed", "crosschecked")
ID = re.compile(r"[1-9][0-9]{16,19}")


def instant(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("missing UTC offset")
    return stamp


def created(pid):
    return datetime.fromtimestamp(((int(pid) >> 22) + 1288834974657) / 1000, KST)


def valid_link(url):
    if (not isinstance(url, str) or len(url) > 8192 or "\\" in url
            or any(c.isspace() or ord(c) < 32 for c in url)):
        return False
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname) and parts.username is None


def classify(post, incoming=None):
    # Only attach the corresponding revision's metadata. Preserve original
    # text, URL, references and usage even when the feed has expanded a t.co link.
    result = dict(post)
    if (incoming is not None and post["latest_id"] == incoming["latest_id"]
            and (post["text"] == incoming["text"] or content_kind(post) != "text")):
        if incoming.get("content_kind", "text") != "text":
            result["content_kind"] = incoming["content_kind"]
        if incoming.get("media_links"):
            result["media_links"] = incoming["media_links"]
    kind = content_kind(result)
    if kind != "text" and post["kind"] != "repost":
        result["content_kind"] = kind
    if not eligible(result) and result.get("analysis") is not None:
        if result.get("archived_analysis") is not None:
            raise ValueError("refusing to overwrite an archived analysis")
        result["archived_analysis"] = result["analysis"]
        result["analysis"] = None
    return result


def revision_history(post):
    history = list(post.get("analysis_history", []))
    for field in ("archived_analysis", "analysis"):
        if post.get(field) is not None:
            history.append({"latest_id": post["latest_id"], "text": post["text"],
                            "analysis": post[field]})
    return {"analysis_history": history} if history else {}


def convert(row, checked):
    pid, edits = row["id"], row["edit_ids"]
    if (not isinstance(edits, list) or not edits or not all(isinstance(i, str) and ID.fullmatch(i) for i in edits)
            or edits != sorted(set(edits), key=int) or edits[-1] != pid
            or created(edits[0]).date().isoformat() < "2025-06-04" or created(pid) > checked):
        raise ValueError("invalid post date or edit history")
    text = row["text"]
    links = row.get("media_links", [])
    if (row["url"] != f"https://x.com/{HANDLE}/status/{pid}"
            or row["verification"] not in VERIFIED
            or row["kind"] not in ("original", "reply", "quote", "unknown")
            or not isinstance(text, str) or len(text) > 50000
            or (not text.strip() and row.get("content_kind", "text") == "text")
            or not isinstance(links, list) or not all(valid_link(v) for v in links)):
        raise ValueError("invalid verified post")
    values = row.get("metrics") or {}
    stamp = row.get("metrics_at")
    if (not isinstance(values, dict) or set(values) - set(METRICS)
            or any(type(v) is not int or v < 0 for v in values.values())
            or bool(stamp) != bool(values) or (stamp and not created(pid) <= instant(stamp) <= checked)):
        raise ValueError("invalid metric snapshot")
    return dict(id=edits[0], latest_id=pid, edit_ids=edits, supplemental=True,
                created_at=created(edits[0]).isoformat(timespec="milliseconds"),
                latest_created_at=created(pid).isoformat(timespec="milliseconds"),
                kind=row["kind"], text=text, url=row["url"], author={"handle": HANDLE, "name": "이재명"},
                content_kind=content_kind(row), media_links=list(dict.fromkeys(links)),
                text_source=row["verification"], text_review_needed=False,
                metrics={key: values.get(key) for key in METRICS}, metrics_at=stamp,
                metrics_source="FxTwitter" if values else None, quote=None, references=[], links=[],
                analysis=None, approval={}, media_publishers=[], media_unresolved=[], media_candidate_count=0)


def merge(db, feed, now):
    checked = instant(feed["checked_at"])
    prior = db.get("supplemental") or {}
    if (feed["version"] != 1 or feed["handle"] != HANDLE or not feed["posts"]
            or feed["status"] not in ("ok", "partial", "failed")
            or type(feed["pending"]) is not int or feed["pending"] < 0
            or not isinstance(feed["warnings"], list) or not all(isinstance(w, str) for w in feed["warnings"])
            or checked > now + timedelta(minutes=5)
            or (prior and checked < instant(prior["checked_at"]))):
        raise ValueError("empty, invalid or older feed")
    posts = list(db["posts"])
    if not posts or len(posts) != db["counts"]["total"]:
        raise ValueError("invalid baseline")
    owners = {}
    for n, post in enumerate(posts):
        for alias in (post["id"], post["latest_id"], *post["edit_ids"]):
            if owners.setdefault(alias, n) != n:
                raise ValueError("conflicting dashboard IDs")
    added = 0
    # Link revisions before processing a standalone copy of the same ID.
    # For [A, B], [B, C] and [C], the result must be independent of feed order.
    stale = now - checked > timedelta(hours=48)
    # A failed or stale feed may carry an old archive. Publish its warning,
    # while preserving the last accepted content and metric snapshots.
    incoming = [] if stale or feed["status"] == "failed" else [convert(row, checked) for row in feed["posts"]]
    incoming.sort(key=lambda p: (len(p["edit_ids"]) == 1, int(p["latest_id"]), -len(p["edit_ids"])))
    for item in incoming:
        aliases = item["edit_ids"]
        matches = {owners[i] for i in aliases if i in owners}
        if len(matches) > 1:
            raise ValueError("cross-post alias conflict")
        if matches:
            idx = matches.pop()
            old = posts[idx] = classify(posts[idx], item)
            # Keep API text and metadata for historical records.
            owners.update(dict.fromkeys(aliases, idx))
            if not old.get("supplemental"):
                continue
            history = sorted(set(old["edit_ids"]).union(aliases), key=int)
            if int(item["latest_id"]) > int(old["latest_id"]):
                # Never attach the previous version's scores to the new text.
                posts[idx] = {**item, **revision_history(old), "id": history[0], "edit_ids": history,
                              "created_at": created(history[0]).isoformat(timespec="milliseconds")}
                continue
            if old["edit_ids"] != history:
                old = {**old, "id": history[0], "edit_ids": history,
                       "created_at": created(history[0]).isoformat(timespec="milliseconds")}
                posts[idx] = old
            if old["latest_id"] != item["latest_id"] or old["text"] != item["text"]:
                continue
            if item["metrics_at"] and (not old.get("metrics_at") or
                                       instant(old["metrics_at"]) < instant(item["metrics_at"])):
                posts[idx] = {**old, **{k: item[k] for k in ("metrics", "metrics_at", "metrics_source")}}
            continue
        for alias in aliases:
            owners[alias] = len(posts)
        posts.append(item)
        added += 1
    # Run once over the entire archive, including posts absent from the feed.
    # A failed or stale fetch must never migrate or reclassify old records.
    totals = db["counts"]
    if incoming:
        posts = attach_approval([classify(post) for post in posts], db.get("polls", []))
        totals = {**totals, **counts(posts)}
    posts.sort(key=lambda p: instant(p["created_at"]), reverse=True)
    info = dict(checked_at=feed["checked_at"], latest_post_at=posts[0]["created_at"],
                last_added_at=feed["checked_at"] if added else prior.get("last_added_at"),
                added=prior["added"] if prior.get("checked_at") == feed["checked_at"] and not added else added,
                total=sum(bool(p.get("supplemental")) for p in posts),
                pending=feed["pending"], status="stale" if stale else feed["status"], warnings=feed["warnings"])
    return {**db, "posts": posts, "counts": totals, "supplemental": info}


def read_published():
    req = urllib.request.Request(FEED, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.geturl() != FEED:
            raise ValueError("unexpected feed redirect")
        return json.loads(r.read(12_000_000))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--feed", type=Path, help="Local feed for offline verification")
    parser.add_argument("--dashboard", type=Path, default=DASHBOARD)
    args = parser.parse_args()
    db = json.loads(args.dashboard.read_text(encoding="utf-8"))
    feed = json.loads(args.feed.read_text(encoding="utf-8")) if args.feed else read_published()
    result = merge(db, feed, datetime.now(KST))
    info = result["supplemental"]
    if db != result:
        temp = args.dashboard.with_suffix(".tmp")
        temp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        temp.replace(args.dashboard)
    print(result["counts"], info)
    if info["status"] == "partial":
        print("::warning::Some discovery paths failed or posts await verification")
    if info["status"] in ("failed", "stale"):
        print("::error::No recent successful collection. Existing posts retained.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
