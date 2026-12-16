"""Prepare, validate and apply direct Codex readings. No model or network client."""
import argparse
import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[1] / "data/dashboard.json"
MODEL = "Codex"
VERSION = "direct-1"
KST = timezone(timedelta(hours=9))
FIELDS = {"topics", "purpose", "secondary_purposes", "target", "scores", "summary", "keywords"}
CONTENT_KINDS = ("text", "link_only", "media_only", "video_only")
LINK = re.compile(r"https?://[^\s<>]+", re.I)
PICTURE = re.compile(r"(?:https?://)?pic\.(?:twitter|x)\.com/\S+", re.I)
VIDEO_LINK = re.compile(r"https?://(?:(?:www\.|m\.)?youtube\.com|youtu\.be)/", re.I)
VIDEO_FILE = re.compile(r"[^<>\n]+\.(?:mp4|mov|webm|avi|m4v|mkv)", re.I)
OTHER_MEDIA_FILE = re.compile(r"[^<>\n]+\.(?:png|jpe?g|gif|webp|mp3|wav)", re.I)


def content_kind(post):
    """Distinguish a verified post from text we can actually score."""
    kind = post.get("content_kind", "text")
    if kind not in CONTENT_KINDS:
        raise ValueError("invalid content kind")
    if kind != "text":
        return kind
    text = html.unescape(post.get("text") or "")
    body = LINK.sub("", PICTURE.sub("", text)).strip()
    # A short original comment remains eligible, even before a link.
    if not body:
        if VIDEO_LINK.search(text):
            return "video_only"
        return "media_only" if not text.strip() or PICTURE.search(text) else "link_only"
    if body.startswith("<") and body.endswith(">"):
        filename = body[1:-1].strip()
    elif any(c.isspace() for c in body):
        # An actual comment before a filename is still original language.
        return "text"
    else:
        filename = body
    if VIDEO_FILE.fullmatch(filename):
        return "video_only"
    if OTHER_MEDIA_FILE.fullmatch(filename):
        return "media_only"
    return "text"


def eligible(post):
    return (post["kind"] != "repost" and not post.get("text_review_needed")
            and content_kind(post) == "text")


def key(post):
    # A correction to the text without a new X edit ID also invalidates a draft.
    return hashlib.sha256((post["latest_id"] + "\n" + post["text"]).encode()).hexdigest()


def reviewable(post):
    return eligible(post) and post.get("analysis") is None


def pending(db):
    return {p["id"]: {"latest_id": p["latest_id"], "text": p["text"], "kind": p["kind"],
                      "source_sha256": key(p)} for p in db["posts"] if reviewable(p)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def words(values, low, high):
    return (isinstance(values, list) and low <= len(values) <= high
            and all(isinstance(v, str) and v.strip() for v in values)
            and len(values) == len(set(values)))


def validate(post, a, taxonomy):
    pid = post["id"]
    require(eligible(post) and a.get("source_sha256") == key(post), f"{pid}: stale review")
    require(words(a["topics"], 1, 3) and set(a["topics"]) <= set(taxonomy["topics"]), f"{pid}: topics")
    require(words(a["secondary_purposes"], 0, 2) and a["purpose"] not in a["secondary_purposes"]
            and {a["purpose"], *a["secondary_purposes"]} <= set(taxonomy["purposes"]), f"{pid}: purpose")
    require(a["target"] in taxonomy["targets"], f"{pid}: target")
    require(words(a["keywords"], 2, 6) and isinstance(a["summary"], str) and a["summary"].strip(), f"{pid}: summary")
    require(set(a["scores"]) == set(taxonomy["scores"]), f"{pid}: dimensions")
    n = 0
    for dimension, rating in a["scores"].items():
        path = f"{pid}: {dimension}"
        require(set(rating) == {"score", "reason", "evidence"}, path)
        value, reason, quotes = rating["score"], rating["reason"], rating["evidence"]
        require(type(value) is int and 1 <= value <= 5, path + ": score")
        require(isinstance(reason, str) and reason.strip(), path + ": reason")
        require(words(quotes, 1 if value >= 4 else 0, 5)
                and all(q in post["text"] for q in quotes), path + ": evidence")
        n += len(quotes)
    require(n > 0, f"{pid}: missing evidence")
    return n


def counts(posts):
    active = [p for p in posts if eligible(p)]
    return {"total": len(posts), "analysis_eligible": len(active),
            "analyzed": sum(p.get("analysis") is not None for p in active)}


def check(db):
    direct = quotes = 0
    require(all(db["counts"][k] == n for k, n in counts(db["posts"]).items()), "dashboard counts mismatch")
    require(len(set(p["id"] for p in db["posts"])) == len(db["posts"]), "duplicate post")
    for p in db["posts"]:
        a = p.get("analysis")
        if not a:
            continue
        require(eligible(p), f"{p['id']}: post cannot carry a language analysis")
        if a.get("model") == MODEL:
            quotes += validate(p, a, db["taxonomy"])
            direct += 1
    return dict(direct=direct, quotes=quotes, pending=len(pending(db)), **db["counts"])


def apply(db, drafts, now):
    require(isinstance(drafts, dict) and drafts, "no reviews supplied")
    require(drafts.keys() <= pending(db).keys(), "unknown, already analyzed or ineligible post")
    stamp = now.astimezone(KST).isoformat(timespec="seconds")
    posts = []
    for p in db["posts"]:
        if p["id"] in drafts:
            a = drafts[p["id"]]
            require(set(a) == FIELDS | {"source_sha256"}, "unexpected fields")
            validate(p, a, db["taxonomy"])
            p = {**p, "analysis": {**a, "model": MODEL, "prompt_version": VERSION, "analyzed_at": stamp}}
        posts.append(p)
    result = {**db, "posts": posts, "last_analysis": stamp, "counts": {**db["counts"], **counts(posts)}}
    check(result)
    return result


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key in draft")
    return obj


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["pending", "apply", "check"])
    parser.add_argument("draft", nargs="?", type=Path)
    args = parser.parse_args()
    original = DASHBOARD.read_bytes()
    db = json.loads(original)
    if args.action == "pending":
        print(json.dumps(pending(db), ensure_ascii=False, indent=2))
        return
    if args.action == "apply":
        if not args.draft:
            parser.error("provide a JSON draft")
        drafts = json.loads(args.draft.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        db = apply(db, drafts, datetime.now(KST))
        require(DASHBOARD.read_bytes() == original, "dashboard changed, check again")
        tmp = DASHBOARD.with_suffix(".review.tmp")
        tmp.write_text(json.dumps(db, ensure_ascii=False), encoding="utf-8")
        tmp.replace(DASHBOARD)
    print(check(db))


if __name__ == "__main__":
    main()
