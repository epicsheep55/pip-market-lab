"""Preserve the failed age-only baseline. No data access."""
from collections import Counter
from datetime import datetime, timedelta


def naive(record):
    delay = record['delay_seconds']
    age = (datetime.fromisoformat(record['received_utc'])
           - datetime.fromisoformat(record['quote_utc']))
    return timedelta(seconds=delay) <= age <= timedelta(seconds=delay+120)


def replay(clock_cases):
    samples = [(kind,rec,valid) for kind,rec,_,valid in clock_cases()
               if kind in ('age_and_session','stale_session')]
    errors = Counter(kind for kind,rec,valid in samples if not valid and naive(rec))
    if len(samples)!=114 or errors != {'age_and_session':36, 'stale_session':6}:
        raise AssertionError('age_only_failure')
    return dict(tested=len(samples), false_accepts=errors.total(), categories=dict(errors))
