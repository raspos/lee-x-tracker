"""Prepare, validate and apply direct Codex readings. No model or network client."""
import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[1] / "data/dashboard.json"
MODEL = "Codex"
VERSION = "direct-1"
KST = timezone(timedelta(hours=9))
FIELDS = {"topics", "purpose", "secondary_purposes", "target", "scores", "summary", "keywords"}


def key(post):
    # A correction to the text without a new X edit ID also invalidates a draft.
    return hashlib.sha256((post["latest_id"] + "\n" + post["text"]).encode()).hexdigest()


def reviewable(post):
    return (post["kind"] != "repost" and not post.get("text_review_needed")
            and bool((post.get("text") or "").strip()) and post.get("analysis") is None)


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
    require(post["kind"] != "repost" and a.get("source_sha256") == key(post), f"{pid}: stale review")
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
    return {"total": len(posts), "analysis_eligible": sum(p["kind"] != "repost" for p in posts),
            "analyzed": sum(p.get("analysis") is not None for p in posts)}


def check(db):
    direct = quotes = 0
    require(all(db["counts"][k] == n for k, n in counts(db["posts"]).items()), "dashboard counts mismatch")
    require(len(set(p["id"] for p in db["posts"])) == len(db["posts"]), "duplicate post")
    for p in db["posts"]:
        a = p.get("analysis")
        if not a:
            continue
        require(p["kind"] != "repost", "repost cannot carry a language analysis")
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
