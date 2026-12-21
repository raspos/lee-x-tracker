"""The cloud checks the weekly ledger even when its source hosts are unreachable."""
from datetime import date, datetime, timedelta

from weekly_polls import KST, SOURCES, read_polls


def review(rows, today):
    missing = []
    for agency in SOURCES:
        latest = max(date.fromisoformat(p['published_at'][:10]) for p in rows if p['agency'] == agency)
        weekday = 4 if agency == '한국갤럽' else 0
        expected = today - timedelta(days=(today.weekday() - weekday) % 7)
        # The original 687th report explicitly announced a two-week break.
        if agency == '한국갤럽' and expected in (date(2026, 12, 25), date(2027, 1, 1)):
            expected = date(2026, 12, 18)
        print(agency, '최근 발표', latest, '대조 기준', expected)
        if latest < expected:
            missing.append(agency)
    return missing


if __name__ == "__main__":
    stale = review(read_polls(), datetime.now(KST).date())
    if stale:
        raise SystemExit("발표·휴간 또는 수집기 확인 필요 · " + ", ".join(stale))
