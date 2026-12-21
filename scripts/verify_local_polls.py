"""Verify one weekly release against main without changing this checkout.

Dry run by default. Only --dispatch may send new, public CSV rows to the
existing weekly workflow. Never use this when automated access is restricted.
"""
import argparse
from datetime import datetime, timezone, timedelta
from hashlib import sha1
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
REPO = "raspos/lee-x-tracker"
WORKFLOW = ".github/workflows/weekly-polls.yml"
CODE = (WORKFLOW, "scripts/verify_local_polls.py", "scripts/refresh_polls.py",
        "scripts/weekly_polls.py", "scripts/poll_gallup.py", "scripts/poll_realmeter.py")
PUBLICATIONS = {
    "gallup": r"https://www\.gallup\.co\.kr/gallupdb/reportContent\.asp\?seqNo=[0-9]+",
    "realmeter": r"https://www\.news1\.kr/politics/[a-z-]+/[0-9]{6,10}",
}


def gh(*args):
    # Reading this public repo should not spawn an authenticated CLI or ask
    # the desktop credential manager to unlock when no release has changed.
    if args[0] == "api":
        endpoint = args[1]
        if not endpoint.startswith("repos/" + REPO + "/") or ".." in endpoint:
            raise ValueError("unexpected snapshot path")
        accept = "application/vnd.github.raw+json" if "/contents/" in endpoint else "application/vnd.github+json"
        url = "https://api.github.com/" + endpoint
        with urlopen(Request(url, headers={"Accept": accept, "User-Agent": "databrew-verified-polls"}), timeout=24) as r:
            if r.status != 200 or r.geturl() != url:
                raise ValueError("unexpected snapshot response")
            data = r.read(16_000_001)
            if not data or len(data) > 16_000_000:
                raise ValueError("invalid snapshot size")
            return data
    if args[:3] != ("workflow", "run", "weekly-polls.yml"):
        raise ValueError("unexpected dispatch")
    # No shell or interactive prompts. Do not echo subprocess output on failure.
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", GH_HOST="github.com")
    for name in ("GH_DEBUG", "GH_FORCE_TTY"):
        env.pop(name, None)
    executable = str(Path(os.environ["ProgramFiles"]) / "GitHub CLI/gh.exe") if os.name == "nt" else "gh"
    result = subprocess.run([executable, *args], env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=60,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("GitHub command failed")
    return result.stdout


def read_main():
    sha = json.loads(gh("api", f"repos/{REPO}/git/ref/heads/main"))["object"]["sha"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid main commit")
    return sha


def blob_id(data):
    # Git's blob identifier, including the size header, for byte-for-byte comparison.
    return sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def verify_code(commit):
    tree = json.loads(gh("api", f"repos/{REPO}/git/trees/{commit}?recursive=1"))
    if tree.get("truncated") is not False:
        raise ValueError("Incomplete Git tree")
    blobs = {e["path"]: e["sha"] for e in tree["tree"]
             if e["type"] == "blob" and e["mode"] in ("100644", "100755")}
    for name in CODE:
        path = ROOT / name
        if path.resolve() != path:
            raise ValueError("Unexpected source path")
        code = path.read_bytes()
        if blobs.get(name) not in (blob_id(code), blob_id(code.replace(b"\r\n", b"\n"))):
            raise ValueError("Local collection code differs from main")
    return blobs


def snapshot(name, commit, blobs, folder):
    relative = "data/" + name
    content = gh("api", f"repos/{REPO}/contents/{relative}?ref={commit}",
                 "-H", "Accept: application/vnd.github.raw+json")
    if not content or blob_id(content) != blobs.get(relative):
        raise ValueError("Published file does not match main")
    path = folder / name
    path.write_bytes(content)
    return path


def run(agency, dispatch=False):
    if agency not in PUBLICATIONS:
        raise ValueError("Unknown agency")
    commit = read_main()
    blobs = verify_code(commit)
    if dispatch and not re.search(rb"(?m)^\s+verified_rows:\s*$", (ROOT / WORKFLOW).read_bytes()):
        raise ValueError("Verified row workflow unavailable")
    # Only import the local collector once the tracked source files agree.
    import refresh_polls as polls
    if Path(polls.__file__).resolve() != ROOT / "scripts/refresh_polls.py":
        raise ValueError("Unexpected local collector")
    with tempfile.TemporaryDirectory(prefix="weekly-polls-") as folder:
        ledger = snapshot("weekly_polls.csv", commit, blobs, Path(folder))
        data = snapshot("dashboard.json", commit, blobs, Path(folder))
        added, verified = polls.refresh(agency, polls.PublicSource(), datetime.now(polls.KST),
                                        ledger=ledger, data=data, apply=False)
    if len(added) > 2 or any(
        set(row) != set(polls.FIELDS) or row["agency"] != polls.AGENCIES[agency]
        or not re.fullmatch(PUBLICATIONS[agency], row["source_url"]) for row in added
    ):
        raise ValueError("Unexpected weekly submission")
    if dispatch and added:
        if read_main() != commit:
            raise ValueError("Main changed during verification")
        payload = json.dumps(added, ensure_ascii=False, separators=(",", ":"))
        gh("workflow", "run", "weekly-polls.yml", "--repo", REPO, "--ref", "main",
           "-f", "agency=" + agency, "-f", "verified_rows=" + payload)
    result = {"agency": agency, "commit": commit, "verified": len(verified),
              "new_rows": len(added), "dispatch_requested": bool(dispatch and added)}
    print(json.dumps(result))
    return result


def receipt(agency, fields):
    if not os.environ.get("LOCALAPPDATA"):
        return
    folder = Path(os.environ["LOCALAPPDATA"]) / "databrew-analytics" / "weekly"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")
    with (folder / (agency + ".jsonl")).open("a", encoding="utf8") as f:
        print(json.dumps({"checked_at": stamp, **fields}), file=f)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--agency", required=True, choices=tuple(PUBLICATIONS))
    parser.add_argument("--dispatch", action="store_true")
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    try:
        result = run(args.agency, args.dispatch)
        if args.dispatch:
            receipt(args.agency, result)
    except HTTPError as exc:
        receipt(args.agency, {"error": "HTTP " + str(exc.code)})
        raise SystemExit(f"HTTP {exc.code}. Stop and check source access.") from None
    except (URLError, TimeoutError):
        receipt(args.agency, {"error": "source_connection"})
        raise SystemExit("Source connection failed. No dispatch.") from None
    except Exception as exc:
        receipt(args.agency, {"error": type(exc).__name__})
        # Never include raw responses, commands or local authentication material.
        raise SystemExit(f"Weekly verification stopped ({type(exc).__name__}). Review before retrying.") from None


if __name__ == "__main__":
    main()
