"""Validate and pin the reporting files without loading prices or creating trades."""
from pathlib import Path
from decimal import Decimal as D
import runpy
import re
import sys

HERE = Path(__file__).resolve().parent
code = runpy.run_path(str(HERE/'check.py'))
sha, read, pack, save, key = [code[k] for k in ('sha','read','pack','save','key')]


def index(name):
    rows = read(HERE/name)
    records = {key(r):r for r in rows}
    assert len(rows) == len(records) == 8 and set(records) == set(code['CASES'])
    return records


def release(create):
    assert sha(HERE/'Agreement.json') == '06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9'
    assert sha(HERE/'recovery/Attribution.csv') == '7dd3594dda36fd9739e98190bc2d4ed7afefeed0e3ce80bc4d17a31c34e218ac'
    info = code['reconcile']()
    runpy.run_path(str(HERE/'difference.py'))['run']()
    diff, independent, pairs, accounts = map(index,['Difference.csv','recovery/Attribution.csv',
                                                     'expansion/Pairs.csv','Accounts.csv'])
    text = (HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for case, a in diff.items():
        b, pair, account = independent[case], pairs[case], accounts[case]
        for pre, label in [('removed','old_only'), ('added','new_only')]:
            for k,w in [('count','count'),('gains','wins'),('losses','losses'),
                        ('net_gains','positive'),('net_losses','negative'),('net','net')]:
                assert D(a[pre+'_'+k]) == D(b[label+'_'+w]), (case,pre,k)
        for k,w in [('common','common_change_count'),('common_change','common_change_net'),
                    ('delta','net_change'),('cost_saved','cost_saving'),('gross_change','gross_change')]:
            assert D(a[k]) == D(b[w]), (case,k)
        for which in ['old','new']:
            assert D(a[which+'_cash']) == 8+D(pair[which+'_net_usd'])
        assert D(account['no_asset']) == 8+D(pair['new_net_without_strongest_usd'])
        assert D(account['cash']) == D(a['new_cash'])
        window,feed,micro = case
        label = [window.title(), {'kucoin':'KuCoin','binance':'Binance'}[feed],
                 'Base' if micro=='0' else 'Extra', account['sales']]
        label += [f'{D(a[col]):.4f}' for col in ['old_cash','new_cash','cost_saved']]
        label += [f"{D(a['delta']):+.4f}"]
        assert '| '+' | '.join(label)+' |' in text, label
        if window=='restart':
            assert (a['days'],a['hours'],a['blocked_count'],a['blocked_losses']) == ('122','2928','16','13')
            assert (a['old_hours'],a['new_hours']) == ('840','576')
        else:
            assert (a['days'],a['hours']) == ('487','11688')
            assert a['blocked_count'] == ('92' if feed=='kucoin' else '85')
    overlap = read(HERE/'breadth/Comparison.csv')
    assert len(overlap) == len({(x['window'],x['micro']) for x in overlap}) == 4
    for row in overlap:
        ku,bi = [diff[row['window'],feed,row['micro']] for feed in ('kucoin','binance')]
        assert D(ku['delta']) == D(row['kucoin_change']) and D(bi['delta']) == D(row['binance_change'])
        assert abs(D(ku['new_cash'])-D(bi['new_cash'])) == D(row['limited_spread'])
        assert abs(D(ku['old_cash'])-D(bi['old_cash'])) == D(row['daily_spread'])
    assert sum(int(x['common']) for x in diff.values()) == 454
    for doc in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf-8')):
            if link != 'Release.json':
                assert (doc.parent/link).is_file(), (doc,link)
    files = {f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
             if f.is_file() and f.name != 'Release.json' and f.suffix in
             {'.md','.json','.csv','.txt','.py'}}
    manifest = dict(owners=['ideas','steady','dip','recovery','retest','critic','residual',
                            'downside','expansion','breadth'], historical=True, passed=info['passed'],
                    new_quote_pairs=0, key=['window','feed','micro'], cases=len(diff),
                    full_hours=11688, restart_hours=2928, calendar_overlap=True,
                    matched_original_lots=454, differences_reconciled=True, files=files)
    print('Release.json',save('Release.json',pack(manifest),create))


if __name__=='__main__':
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in ([],['create']):
        raise SystemExit('Requires Python 3.12 -B -I -S')
    release(bool(sys.argv[1:]))
