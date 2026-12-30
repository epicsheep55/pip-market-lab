"""PIP-233. Descriptive metrics and one preregistered breadth condition."""
from decimal import Decimal as D, localcontext
from source import PRECISION, SECTORS, check, change, fmt, metadata

def above(history, i):
    check(199 <= i < len(history), '200 closes required')
    return history[i] * 200 > sum(history[i - 199:i + 1])

def signal(prices, i):
    absent = [k for k in SECTORS if k not in prices]
    flags = ({k: above(prices[k], i) for k in SECTORS if k in prices} if i >= 199 else {})
    trend = above(prices['SPY'], i) if i >= 199 else None
    count = sum(flags.values())
    reason = []
    if i < 252:
        reason.append(f'{252 - i} more completed sessions needed')
    if absent:
        reason.append('Missing original sectors ' + ', '.join(absent))
    ready = not reason
    if ready:
        if not trend:
            reason.append('SPY is at or below its 200-session average')
        if count < 5:
            reason.append('Fewer than five of the nine original sectors lead their 200-session averages')
    status = 'withheld' if not ready else ('cash' if reason else 'matched')
    if not reason:
        reason.append('SPY and at least five original sectors are above their 200-session averages')
    return {
        'status': status, 'reasons': reason, 'spy_above_200': trend, 'sector_above_200': flags,
        'sectors_evaluated': len(flags), 'sectors_above_200': count, 'required_sectors': 9,
        'missing_sectors': absent,
        'trend_only': bool(trend) if i >= 252 else None
    }

def scan(a):
    with localcontext() as ctx:
        ctx.prec = PRECISION
        ps = a.prices
        i = len(a.dates) - 1
        spy = ps['SPY']
        rows = []
        breadth = dict(above_sma_200=[], positive_63=[], ahead_of_spy_63=[])
        for k, seq in ps.items():
            item = {'ticker': k, 'close': fmt(seq[i])}
            need = []
            for n in (21,63,252):
                item[f'return_{n}_pct'] = fmt(change(seq[i], seq[i-n])) if i >= n else None
                if i < n:
                    need.append(f'{n+1} sessions for the {n}-session return')
            item['drawdown_252_pct'] = fmt(change(seq[i], max(seq[i-251:i+1]))) if i >= 251 else None
            if i < 251:
                need.append('252 sessions for trailing drawdown')
            item['sma_200'] = fmt(sum(seq[i-199:i+1])/200) if i >= 199 else None
            item['above_sma_200'] = above(seq, i) if i >= 199 else None
            if i < 199:
                need.append('200 sessions for the average')
            item['excess_63_pp'] = (fmt(change(seq[i], seq[i-63]) - change(spy[i], spy[i-63]))
                                     if i >= 63 else None)
            item['missing_reasons'] = need
            rows.append(item)
            if k == 'SPY':
                continue
            if i >= 199:
                breadth['above_sma_200'].append(item['above_sma_200'])
            if i >= 63:
                breadth['positive_63'].append(seq[i] > seq[i-63])
                breadth['ahead_of_spy_63'].append(seq[i] * spy[i-63] > spy[i] * seq[i-63])
        data = {
            **metadata(a), 'kind': 'scan',
            'coverage': {'symbol_count':len(ps), 'fully_scanned':len(ps) if i >= 252 else 0,
                         'sessions_needed_for_full_metrics':max(0,252-i), 'observed_internal_session_gaps':0},
            'breadth': {k:{'matched':sum(v),'eligible':len(v)} for k,v in breadth.items()},
            'market': signal(ps, i),
            'interpretation': [
                'Breadth counts exclude SPY. Instruments may own the same companies.',
                'The drawdown measures the current close against its highest close in 252 sessions.',
                'A matched condition is a research observation. The separate monthly test acts only at preset dates.',
                'The comparison set is fixed and can contain surviving assets selected after the fact.'
            ],
            'instruments': rows
        }
        return data
