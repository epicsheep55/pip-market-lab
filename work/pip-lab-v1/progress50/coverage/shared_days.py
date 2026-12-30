"""Count file identities only. Purchase dates through sale dates. No downloads or queries."""
import sys
from pathlib import Path
from datetime import datetime,timedelta
import json
from collections import Counter,defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calendar_check import HERE,DIR,D,rows,hashed,pack,keep
def main():
    assert hashed(HERE/'Calendar.json')=='9db27db1daca6b94ba2f7adce0fef0175ec719d25d12509e1cc7888a4fd63bd4'
    source=json.loads((HERE/'Calendar.json').read_bytes())
    assert hashed(DIR/'Sales.csv')==source['files']['Sales.csv']
    all_days=defaultdict(Counter)
    names={'early':'Binance','later':'KuCoin','recent':'KuCoin'}
    for r in rows(DIR/'Sales.csv'):
        if r['micro'] not in ('0','200'):continue
        e,t=(datetime.fromisoformat(r[k])for k in ('entry','exit'))
        assert e.utcoffset()==t.utcoffset()==timedelta(0)
        k='|'.join(r[i]for i in ('period','strategy','micro'))
        assert e<=t<=e+timedelta(days=1)
        span=(t.date()-e.date()).days+1
        for i in range(span):
            key=(names[r['period']],r['symbol'],(e.date()+timedelta(days=i)).isoformat())
            all_days[k][key]+=1
    assert set(all_days)==set(source['rows'])
    def count(groups,coin=None):
        files=Counter()
        separate=0
        for g in groups:
            keep_group={k:v for k,v in all_days[g].items() if coin==None or k[1]==coin}
            separate+=len(keep_group)
            files.update(keep_group)
        return dict(per_position=files.total(),within_account=separate,shared=len(files),
                 repeated_inside=files.total()-separate,repeated_across=separate-len(files),peak_reuse=max(files.values(),default=0))
    answer={}
    for label,periods in (('early',{'early'}),('later',{'later'}),('recent',{'recent'}),
                             ('KuCoin',{'later','recent'}),('all',set(names))):
        keys=[k for k in all_days if k.split('|')[0]in periods]
        answer[label]={'all':count(keys),'ZEC':count(keys,'ZEC')}
    first=['later|weekly|0']
    answer['weekly_base']={'all':count(first),'ZEC':count(first,'ZEC')}
    for coin in ('all','ZEC'):
        for field in ('per_position','within_account','shared'):
            assert answer['early'][coin][field]+answer['KuCoin'][coin][field]==answer['all'][coin][field]
    return dict(shares=answer,per_account={n:count([n]) for n in sorted(all_days)},
                input=hashed(HERE/'Calendar.json'),method=hashed(HERE/'shared_days.py'))
if __name__=='__main__':
    cmd,=sys.argv[1:]
    assert cmd in ('save','verify')
    result=main()
    print(keep(HERE/'SharedDays.json',pack(result),cmd=='save'))
    for k,v in result['shares'].items():print(k,*(list(s.values()) for s in v.values()))
