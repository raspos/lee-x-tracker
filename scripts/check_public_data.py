"""Check the actual public dashboard without calling any counters."""
from hashlib import sha256
from time import sleep
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from weekly_polls import DATA

URL = "https://leex.databrew.co.kr/data/dashboard.json"


def main():
    expected = DATA.read_bytes()
    for attempt in range(10):
        sleep(15)
        try:
            with urlopen(Request(URL, headers={"Cache-Control": "no-cache"}), timeout=14) as response:
                if response.geturl() != URL:
                    raise ValueError("unexpected dashboard redirect")
                if response.read(len(expected) + 1) == expected:
                    print("Verified public dashboard SHA-256", sha256(expected).hexdigest())
                    return
        except HTTPError as exc:
            if exc.code < 500:
                raise
        except (TimeoutError, URLError):
            if attempt > 1:
                raise
    raise SystemExit("Dashboard published bytes do not match. Check Pages before re-running.")


if __name__ == "__main__":
    main()
