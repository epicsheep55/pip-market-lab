"""PIP-253, local coverage only. No network, prices exported or performance computed."""
import datetime as dt
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "multi_asset"
sys.path.insert(0, str(BASE))
import source

# HerdingAI output/universe.csv Equity (single stock), metadata checked 2026-12-29 UTC.
COMPANIES = """AAPL MSFT NVDA AVGO ORCL ADBE CRM INTC AMD CSCO QCOM TXN IBM NOW INTU UBER PANW SNOW MU GOOGL META VZ TMUS CMCSA T NFLX DIS AMZN TSLA HD MCD NKE SBUX LOW BKNG F GM MAR TJX WMT KO PEP PG COST MDLZ CL TGT PM MO EL JNJ UNH LLY PFE ABBV MRK TMO ABT DHR BMY ISRG ELV CI CVS JPM BAC WFC GS MS BLK V MA AXP SCHW CB BRK-B SPGI C USB PNC AIG BA CAT GE HON UPS UNP RTX DE LMT ADP ITW FDX NSC WM LHX XOM CVX COP SLB EOG PSX MPC KMI WMB OXY LIN APD NEM FCX DOW CTVA ECL NEE DUK SO AEP EXC SRE D PLD AMT CCI EQIX SPG PSA WELL O""".split()
SHA = '89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b'


def inspect():
    assert len(set(COMPANIES)) == len(COMPANIES) == 128
    assert hashlib.sha256((BASE / 'Daily.parquet').read_bytes()).hexdigest() == SHA
    dates = source.session_set()
    assert len(dates) == 2902
    con, data = source.open_file()
    try:
        columns = data.columns
        assert len(set(columns)) == len(columns) == 343 and 'Date' in columns
        assert set(COMPANIES) <= set(columns)
        rows = data.project(','.join('"' + s + '"' for s in ['Date'] + COMPANIES)).filter(
            '"Date" >= DATE \'2014-12-31\' and "Date" <= DATE \'2026-07-17\'').order('"Date"').fetchall()
    finally:
        con.close()
    calendar = set(dates)
    def valid(v):
        return v is not None and math.isfinite(v) and v > 0
    ok = {}
    extras = []
    for date, *v in rows:
        d = date.date().isoformat() if isinstance(date, dt.datetime) else date.isoformat()
        if d not in calendar:
            assert not any(map(valid, v))
            extras.append(d)
            continue
        assert d not in ok
        ok[d] = {s for s, val in zip(COMPANIES, v, strict=True) if valid(val)}
    assert list(ok) == dates
    gaps = {}
    counts = Counter()
    for s in COMPANIES:
        observed = [d for d in dates if s in ok[d]]
        if not observed:
            gaps[s] = {'empty':True}
            continue
        counts[observed[-1]] += 1
        if len(observed) != len(dates):
            gaps[s] = {'first_within_window': observed[0], 'last_within_window': observed[-1],
                       'internal_missing': [d for d in dates if observed[0] < d < observed[-1] and s not in ok[d]],
                       'total_missing':len(dates)-len(observed)}
    annual = {}
    for year in range(2016, 2027):
        prior = max(d for d in dates if d[:4] == str(year-2))
        end = max(d for d in dates if d[:4] == str(year-1))
        window = [d for d in dates if prior <= d <= end]
        ready = set.intersection(*(ok[d] for d in window))
        annual[year] = dict(from_date=prior, through_date=end, sessions=len(window),
                            all_prior_sessions=len(ready), missing_prior=sorted(set(COMPANIES)-ready),
                            pairs=len(ready)*(len(ready)-1)//2)
    return dict(python=sys.version.split()[0], archive_sha256=SHA, source_sha256=hashlib.sha256((BASE/'source.py').read_bytes()).hexdigest(),
                script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                series=len(columns)-1, companies=len(COMPANIES), sessions=len(dates), empty_non_sessions=extras,
                complete=len(COMPANIES)-len(gaps), incomplete=gaps, last_date_counts=counts,
                missing_controls=sorted(set('FRC SIVB SBNY GOOG'.split())-set(columns)), january=annual)


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2, sort_keys=True))
