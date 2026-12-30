"""Compare two finished calculations. Neither scoring function is imported."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ALIASES = {'Breezy':'breezy','Bizzy':'bizzy','Boozy':'boozy','thirds':'equal'}
COUNTS = Counter()


def equal(a, b, kind):
    if type(a) is not type(b) or a != b:
        raise ValueError((kind, a, b))
    COUNTS[kind] += 1


def check_series(published, independent, final=False):
    equal(set(ALIASES.get(k,k) for k in published), set(independent), 'series_rosters')
    for name, label in published.items():
        amount = independent[ALIASES.get(name,name)]
        if amount is None:
            equal(label, None, 'missing_preserved')
            continue
        exact = Fraction(amount['numerator'], amount['denominator'])
        ratio = exact/8 if final else 1+exact
        equal(Fraction(label['factor']), ratio, 'exact_factors')
        scaled = Decimal(ratio.numerator)/Decimal(ratio.denominator)
        equal(label['percent'], format((scaled-1)*100, '.6f'), 'rounded_percent')
        equal(label['illustrative_end_usd_from_8'], format(scaled*8, '.6f'), 'scaled_usd')


def compare():
    files = [HERE/'Independent.json', HERE.parent/'Results.json']
    pins = {p.name:sha256(p.read_bytes()).hexdigest() for p in files}
    ours, lead = [json.loads(p.read_bytes()) for p in files]
    equal(lead['sha256']['hourly_csv'],ours['inputs']['beebots-30-days-hourly.csv'],'sources')
    equal(lead['sha256']['Plan.md'],ours['inputs']['Plan.md'],'sources')
    for n in ('expected','observed'):
        equal(lead['source'][n],ours[n],'source_counts')
    reconstructed = []
    for gap in lead['source']['gaps']:
        t = datetime.fromisoformat(gap['first_missing'])
        series = [(t+timedelta(hours=i)).strftime('%Y-%m-%dT%H:%MZ') for i in range(gap['missing_hours'])]
        equal(series[-1],gap['last_missing'],'gap_end')
        reconstructed.extend(series)
    equal(reconstructed,ours['missing_utc'],'exact_missing_timestamp_list')
    equal(lead['source']['missing'],len(reconstructed),'source_counts')
    equal(lead['final_incomplete_hours'],ours['tail_hours'],'unused_tail')
    equal(lead['continuous_decisions_utc'],ours['continuous_both'],'continuous_coverage')
    for a,b in zip(lead['weeks'],ours['weeks'],strict=True):
        equal(a['decision_utc'],b['decision_utc'],'clock')
        equal(a['lookback_utc'],b['ranking']['start_utc'],'clock')
        equal(a['delayed_start_utc'],b['observation']['start_utc'],'clock')
        equal(a['finish_utc'],b['observation']['end_utc'],'clock')
        equal(a['lookback_missing'],b['ranking']['missing_count'],'missing_count')
        equal(a['measurement_missing'],b['observation']['missing_count'],'missing_count')
        equal(a['continuous_both_ranges'],b['both_ranges_continuous'],'continuous_coverage')
        equal(a['missing_endpoint_utc'],[w[side+'_utc'] for w in [b['ranking'], b['observation']]
              for side in ['start','end'] if w[side+'_cents'] is None], 'unpriced_endpoints')
        for k,j in [('leader','leader'),('primary_choice','choice'),('next_leader','after')]:
            equal(ALIASES.get(a[k],a[k]),b[j],'rank_and_choice')
        equal(a['retained_first'],b['retained'],'retained')
        check_series(a['prior'],b['prior'])
        check_series(a['outcome'],b['returns'])
    for k,j in [('matched_prefix','common_prefix'),('full_schedule','whole_schedule')]:
        a,b = lead[k],ours[j]
        equal(a['weeks'],b['weeks'],'horizon')
        equal(a['primary_strictly_above_cash_and_thirds'],b['primary_beats_equal_and_cash'],'matched_test')
        check_series(a['compound'],b['end_usd'],True)
    full = ours['whole_schedule']['end_usd']
    def beats(other):
        if full['primary'] is None or full[other] is None:
            return None
        def exact(s):
            return Fraction(full[s]['numerator'],full[s]['denominator'])
        return exact('primary') > exact(other)
    return dict(files=pins, checks=dict(COUNTS), compared=sum(COUNTS.values()), discrepancies=[],
                whole_schedule_primary_beats_cash=beats('cash'), whole_schedule_equal_comparison=beats('equal'),
                note='Known failure against cash. Missing equal-share endpoint leaves matched comparison incomplete.')


if __name__ == '__main__':
    if sys.version_info[:2] != (3,12):
        raise RuntimeError('requires Python 3.12')
    data = compare()
    raw = (json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    path = HERE/'Comparison.json'
    if not path.exists():
        with path.open('xb') as out:
            out.write(raw)
    if path.read_bytes() != raw:
        raise RuntimeError('conflicting comparison')
    print(raw.decode())
