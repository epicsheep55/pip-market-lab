"""Independent aggregate reconciliation. No source-event access."""
from pathlib import Path
from collections import Counter
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import HERE, read, checked, sha, save, m


def verify(label):
    row = read(HERE/(label+'.json'))
    assert row['proof']==checked()
    report = row['data']
    assert not any(s['fit'] for s in report['admission'])
    assert all(s['paid']==0 and s['terminal']==m.BALANCE for s in report['october'])
    books = report['portfolios']
    assert len(books)==16 and len({(s['setup'],s['cut'],s['coverage'],s['policy']) for s in books})==16
    for p in books:
        assert p['cash']==m.BALANCE-p['paid']+p['received']==m.BALANCE+p['closed_change']-p['open_debits']
        assert p['terminal']==(None if p['open'] else p['cash'])
        assert p['purchases']==p['sold']+p['open']
        assert p['received']==sum(s.get('received',0) for s in p['slots'])
        assert p['paid']==sum(s.get('basis',0) for s in p['slots'])
        assert p['open_debits']==sum(s.get('basis',0) for s in p['slots'] if 'after' not in s)
        for s in p['slots']:
            if 'after' in s:
                assert s['after']==s['received']-s['basis']
                assert s['received']==s['gross_usd']-s['exit_fee']
                assert s['gross_usd']>0
            else:
                assert s.get('received') is None
            if s.get('request') is not None:
                assert 1<=s['request']<=13 and s['deadline']==s['request']+2
    for q in report['pairs']:
        compared = [p for p in books if all(p[x]==q[x] for x in ('cut','coverage','setup'))]
        assert len(compared)==2
        if q['priced']==3:
            assert q['difference']==compared[1]['terminal']-compared[0]['terminal']
        else:
            assert q['difference'] is None and q['without_best'] is None
    [candidate] = [p for p in books if (p['setup'],p['cut'],p['coverage'],p['policy'])==('reuse',75,'strict','separate')]
    gains = [r['after'] for r in candidate['slots'] if 'after' in r]
    return dict(wins=sum(v>0 for v in gains),losses=sum(v<0 for v in gains),flat=gains.count(0),
                unknown=candidate['open'],no_entry=3-candidate['purchases'])


if __name__=='__main__':
    membership = read(HERE/'Overlap.json')
    assert membership['proof']==checked()
    assert all(sha(HERE/(label+'.json'))==proof for label,proof in membership['files'].items())
    reports = {label:verify(label) for label in ['opening','late']}
    counts = Counter()
    for results in reports.values():
        counts.update(results)
    assert sum(counts.values())==6
    receipt = {k:sha(HERE/k) for k in ['Before.json','opening.json','late.json','Overlap.json','audit.py']}
    save('After.json',dict(sources=receipt,count_by_sample=reports,total=dict(counts),repeat=counts['wins']==6))
    print('Independent results sealed')
