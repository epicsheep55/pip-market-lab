"""One source challenge before the ECB archive leaves the working directory."""
from audit import HERE, ARCHIVE, Q, DATE0, cross_rates, examine_dates, row_set, loadrows, sha, save, SOURCES
import json

if __name__=='__main__':
    before=json.loads((HERE/'Before.json').read_text())
    assert before['digests'][ARCHIVE.name]==sha(ARCHIVE)
    calculated=cross_rates()
    calendar=examine_dates()
    days={v[-1] for v in calendar.values()}
    for cost,start in [('standard','2016-01'),('stress','2016-01'),('standard','2021-01')]:
        rows=row_set(SOURCES[4],'fixed_ai',cost,'delayed',start)
        for row in rows:
            if Q(row['paid'])>0:
                days.update(calendar[row['month']][3:5])
    derived=HERE.parent/'Derived.csv'
    rates={r['date']:Q(r['ils_per_usd']) if r['ils_per_usd'] else None for r in loadrows(derived)}
    assert set(rates)==days and len(rates)==len(list(loadrows(derived)))
    assert all((d in calculated)==(rates[d] is not None) for d in days)
    error=max(abs(rates[d]-calculated[d]) for d in days if d in calculated)
    assert error < Q('1e-36')
    result = dict(matched_days=len(days&calculated.keys()),missing=sorted(days-calculated.keys()),
                  calendar_dates=len(days),max_absolute_error=error,sha256_derived=sha(derived),
                  sha256_zip=sha(ARCHIVE),sha256_independent=sha(HERE/'Independent.json'))
    save(HERE/'Cross.json',result)
    print(result)
