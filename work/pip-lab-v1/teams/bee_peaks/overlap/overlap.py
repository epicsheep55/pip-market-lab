"""PIP-165. Local-only BeeBots hourly overlap. All USD amounts use integer cents."""
import csv
import hashlib
import io
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

HOME = Path(__file__).resolve().parent
SOURCE = HOME.parents[1] / 'beebots'
CSV = SOURCE / 'beebots-30-days-hourly.csv'
META = SOURCE / 'Sources.json'
CSV_SHA = 'c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308'
META_SHA = '2110391dcd4f98af63d40db30d601ba7af52f5b468a66410ac8fc8eb5a80d65f'
FREEZE_SHA = '60e5692b02ad52c89945503fc4268c2890ca7b6554eddb751fe558e0176d7234'
BEES = ['Breezy', 'Bizzy', 'Boozy']
FIELDS = ['hour_utc', 'breezy_usd', 'bizzy_usd', 'boozy_usd', 'total_usd']
STAMP = '%Y-%m-%dT%H:%MZ'
STEP = timedelta(hours=1)
FIRST = datetime(2026, 9, 25, 17, tzinfo=timezone.utc)
LAST = datetime(2026, 10, 25, 17, tzinfo=timezone.utc)
STAKE = 33_300
THRESHOLDS = (99_900, 100_000)
MASKS = [f'{i:03b}' for i in range(8)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cents(text):
    require(re.fullmatch(r'-?[0-9]+(?:\.[0-9]{1,2})?', text), 'expected exact cents')
    return int(Decimal(text) * 100)


@dataclass(frozen=True)
class Mark:
    hour: datetime
    bees: tuple[int, int, int]
    total: int

    @property
    def timestamp(self):
        return self.hour.strftime(STAMP)

    @property
    def mask(self):
        return ''.join('1' if value > STAKE else '0' for value in self.bees)

    @property
    def residual(self):
        return self.total - sum(self.bees)


def parse(text):
    records = csv.reader(io.StringIO(text, newline=''), strict=True)
    require(next(records) == FIELDS, 'header changed')
    samples = []
    for raw in records:
        require(len(raw) == 5, 'wrong row width')
        dt = datetime.strptime(raw[0], STAMP).replace(tzinfo=timezone.utc)
        require(dt.strftime(STAMP) == raw[0] and dt.minute == 0, 'not on a UTC hour')
        require(FIRST <= dt <= LAST, 'out of range')
        require(not samples or dt > samples[-1].hour, 'out-of-order or duplicate hour')
        amounts = tuple(cents(v) for v in raw[1:])
        require(min(amounts) >= 0, 'negative account balance')
        samples.append(Mark(dt, amounts[:3], amounts[3]))
    require(bool(samples), 'data missing')
    return samples


def read_source():
    receipt = HOME.parent / 'Freeze.json'
    require(sha(receipt) == FREEZE_SHA, 'changed freeze')
    freeze = json.loads(receipt.read_text(encoding='utf-8'))
    require(sha(HOME.parent / 'Plan.md') == freeze['plan_sha256'], 'changed protocol')
    require(freeze['beebots'][META.name] == META_SHA, 'mismatched index receipt')
    require(freeze['beebots'][CSV.name] == CSV_SHA, 'mismatched CSV receipt')
    require(sha(META) == META_SHA, 'changed source index')
    source = json.loads(META.read_text(encoding='utf-8'))['csv']
    require(source['sha256'] == CSV_SHA == sha(CSV), 'changed source data')
    require(CSV.stat().st_size == source['bytes'], 'changed byte count')
    return parse(CSV.read_text(encoding='utf-8-sig'))


def snapshot(mark):
    return dict(mask=mark.mask, hour_utc=mark.timestamp,
                **{f'{name.lower()}_cents': n for name, n in zip(BEES, mark.bees, strict=True)},
                **{f'{name.lower()}_gain_cents': n-STAKE for name, n in zip(BEES, mark.bees, strict=True)},
                total_cents=mark.total, total_gain_cents=mark.total - 3*STAKE,
                sum_cents=sum(mark.bees), residual_cents=mark.residual)


def run_segments(samples):
    """An absent timestamp breaks a continuous run even when the two masks match."""
    segment = []
    for mark in samples:
        if segment and (mark.hour != segment[-1].hour + STEP or mark.mask != segment[-1].mask):
            yield segment
            segment = []
        segment.append(mark)
    if segment:
        yield segment


def describe_run(segment):
    return dict(mask=segment[0].mask, start_utc=segment[0].timestamp,
                end_utc=segment[-1].timestamp, observations=len(segment),
                above_999=sum(m.total > THRESHOLDS[0] for m in segment),
                above_1000=sum(m.total > THRESHOLDS[1] for m in segment))


def classify(marks):
    output = {}
    for threshold in THRESHOLDS:
        usd = threshold // 100
        output[f'above_{usd}'] = sum(m.total > threshold for m in marks)
        output[f'equal_{usd}'] = sum(m.total == threshold for m in marks)
        output[f'below_{usd}'] = sum(m.total < threshold for m in marks)
        require(sum(output[f'{kind}_{usd}'] for kind in ('above', 'equal', 'below')) == len(marks),
                'bad classification count')
    return output


def combinations(samples):
    groups, peaks = [], []
    runs = [describe_run(s) for s in run_segments(samples)]
    for mask in MASKS:
        selected = [m for m in samples if m.mask == mask]
        totals = [m.total for m in selected]
        highest = max(totals, default=None)
        ties = [m for m in selected if m.total == highest]
        peaks.extend(snapshot(m) for m in ties)
        group = dict(mask=mask, observations=len(selected),
                     first_utc=selected[0].timestamp if selected else None,
                     last_utc=selected[-1].timestamp if selected else None,
                     runs=sum(s['mask'] == mask for s in runs), **classify(selected),
                     min_total_cents=min(totals, default=None), max_total_cents=highest,
                     max_net_cents=highest-3*STAKE if selected else None,
                     peak_utc=ties[0].timestamp if ties else None, peak_ties=len(ties))
        groups.append(group)
    require(sum(g['observations'] for g in groups) == len(samples), 'incomplete partition')
    require(sum(r['observations'] for r in runs) == len(samples), 'incomplete run counts')
    for key, n in classify(samples).items():
        require(sum(g[key] for g in groups) == n, 'inconsistent threshold groups')
    return groups, peaks, runs


def coverage(samples):
    present = {s.hour for s in samples}
    expected = (LAST - FIRST) // STEP + 1
    gaps = []
    for i in range(expected):
        hour = FIRST + STEP*i
        if hour in present:
            continue
        if hour - STEP in present or hour == FIRST:
            gaps.append(dict(start_utc=hour.strftime(STAMP), absent=0))
        gaps[-1]['absent'] += 1
        gaps[-1]['end_utc'] = hour.strftime(STAMP)
    require(sum(g['absent'] for g in gaps) + len(samples) == expected, 'calendar mismatch')
    return dict(expected=expected, observations=len(samples), absent=expected-len(samples), gaps=gaps)


def comparison(value, threshold):
    return 'above' if value > threshold else 'equal' if value == threshold else 'below'


def summary(samples):
    highest = max(m.total for m in samples)
    summed_high = max(sum(m.bees) for m in samples)
    changed = []
    for m in samples:
        for threshold in THRESHOLDS:
            reported = comparison(m.total, threshold)
            summed = comparison(sum(m.bees), threshold)
            if reported != summed:
                changed.append(dict(hour_utc=m.timestamp, mask=m.mask, reference_cents=threshold,
                                    reported=reported, summed=summed, residual_cents=m.residual))
    residuals = [m.residual for m in samples]
    return dict(unit='USD cents', bit_order=BEES, positive_bit='strictly above 33300',
                coverage=coverage(samples), **classify(samples),
                observed_combinations=len({m.mask for m in samples}),
                simultaneous_counts={str(n): sum(m.mask.count('1') == n for m in samples)
                                     for n in range(4)},
                recorded_peaks=[snapshot(m) for m in samples if m.total == highest],
                residual_histogram={str(v): residuals.count(v) for v in sorted(set(residuals))},
                classification_changes=changed, displayed_sum_max_cents=summed_high,
                displayed_sum_peak_times=[m.timestamp for m in samples if sum(m.bees) == summed_high])


def csv_bytes(records):
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, records[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue().encode('utf-8')


def json_bytes(data):
    return (json.dumps(data, indent=2)+'\n').encode('utf-8')


def generate():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12 required')
    samples = read_source()
    groups, peaks, runs = combinations(samples)
    result = summary(samples)
    files = {'Combinations.csv': csv_bytes(groups), 'Peaks.csv': csv_bytes(peaks),
             'Runs.csv': csv_bytes(runs), 'Summary.json': json_bytes(result)}
    receipt = dict(run='PIP-165', python=sys.version.split()[0], freeze_sha256=FREEZE_SHA,
                   inputs={CSV.name: CSV_SHA, META.name: META_SHA},
                   code={name: sha(HOME / name) for name in ['overlap.py', 'test_overlap.py']},
                   results={name: hashlib.sha256(blob).hexdigest() for name, blob in files.items()},
                   observations=len(samples), combinations=len(groups), runs=len(runs), peaks=len(peaks))
    files['Receipt.json'] = json_bytes(receipt)
    return files


if __name__ == '__main__':
    require(len(sys.argv) == 2 and sys.argv[1] in {'write', 'check'}, 'use write or check')
    for name, blob in generate().items():
        path = HOME / name
        if sys.argv[1] == 'write' and not path.exists():
            path.write_bytes(blob)
        require(path.read_bytes() == blob, f'mismatch in {name}')
        print(name, sha(path))
