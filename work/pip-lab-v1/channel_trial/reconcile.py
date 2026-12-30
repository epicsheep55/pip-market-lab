"""Reconcile independent PIP-115 and PIP-116 output files and ledger identities."""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
from collections import Counter
import json
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
PIN={
    'channel_trial/Design.json':'b76a1681f78d92bceed2e12660b86fe013d61a47f0507ebc69b88eb5a11635fc',
    'teams/channel_replay/Seal.json':'76f443a0eee8f89b1477beac266964eff88267f8570506838352b26e006718a5',
    'channel_trial/Challenge.json':'16e41d27e3fc9ff7cecfb8f3dee39a4f7891d9eac5c92492bbb7321914346665',
    'channel_trial/Synthetic.json':'ba62cab0a76ac016479b3bdf62687ae6c753a9400ca72e7c4aafbc1bde9189bd',
    'channel_trial/Details.json':'8252167084ebd725c061838b4b262d283b1bc3d132f95637d1e9a8048a1cd90e',
    'channel_trial/Paths.json':'555746338995755a65c07b070eb64ead2e4dc8cc5d2ed97cb00949ac43c5468e',
    'teams/channel_replay/Paths.json':'555746338995755a65c07b070eb64ead2e4dc8cc5d2ed97cb00949ac43c5468e',
    'channel_months/Design.json':'cc23a89ebe61ac1c61ace288924ac825d52226fc14681485778a8ba38adab5d1',
    'teams/channel_month_review/Seal.json':'5b40c0615431252d0eb378d2fcdfaf0183b72d76da60592faff310572d2babc6',
    'channel_months/Comparison.json':'513a2c12915048ab213f32bb8d1ecbe4f9245fdf07204073aeb0519f3d005159',
    'teams/channel_month_review/Comparison.json':'82029f0cb4c2a41e5071d85079dd177105d874b27e8d3bc5773e2b9142c8cc03',
    'teams/channel_month_review/Receipt.json':'07bdd7fcc77f0fb83bb32ce4ce2c2486ba0f63f6a0deea89b797b70d697f18a3',
    'teams/channel_critic/Synthetic.json':'e0eb6266d39a023a8a3b759740522d923b9de643cd5f5cce79f13a8f12596883',
}
def sha(p):return sha256(p.read_bytes()).hexdigest()

def typed(a,b):
    assert type(a)is type(b)
    if isinstance(a,dict):
        assert a.keys()==b.keys()
        return sum(typed(v,b[k])for k,v in a.items())
    if isinstance(a,list):
        assert len(a)==len(b)
        return sum(typed(q,w) for q,w in zip(a,b,strict=True))
    assert a==b
    return 1

def utc(y,m):return int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())

def main():
    assert __debug__
    for key,h in PIN.items():assert sha(LAB/key)==h,key
    def read(k):return json.loads((LAB/k).read_bytes())
    d=read('channel_trial/Design.json')
    for name,h in d['methods'].items():assert sha(HERE/name)==h
    assert sha(HERE/'Plan.md')==d['study']
    assert sha(LAB/'channel_months/Plan.md')==d['paired']
    assert sha(LAB/'channel_months/score.py')==d['paired_method']
    assert sha(LAB/'solana_history/three.csv')==d['history']
    x=read('channel_trial/Paths.json')
    y=read('channel_months/Comparison.json')
    extra=read('channel_trial/Details.json')
    fields=typed(x,read('teams/channel_replay/Paths.json'))
    monthly=typed(y,read('teams/channel_month_review/Comparison.json'))
    assert len(x)==len(extra)==120
    allcases={}
    windows=dict(full=(utc(2024,4),utc(2026,12)),early=(utc(2024,4),utc(2025,8)),late=(utc(2025,8),utc(2026,12)))
    names=['JUPUSDT','PYTHUSDT','RAYUSDT']
    charges=dict(standard=(1260,46041),ceiling=(3000,46041),stress=(3000,46041),existing=(1260,0),free=(0,0))
    for rule,period,cost,omit in product(['hold','channel'],windows,charges,['none',*names]):
        key='|'.join([rule,period,cost,omit])
        p=x[key]
        assert not p['unresolved'] and None not in p['passive'].values()
        people=set(names)-{omit}
        assert people==set(p['passive'])
        assert len(p['ledger'])==p['sales']
        assert p['best']==max(v[-1]for v in p['ledger'])>0
        begin,until=windows[period]
        f,dep=charges[cost]
        prev=begin-1
        seen=set()
        cash=8000000
        exits=Counter()
        for symbol,d,e,s,reason,b,credit,net in p['ledger']:
            assert symbol in people and d%21600==0 and prev<d<e<s<until
            assert e==d+3600 and d+97*3600<until and s%3600==0
            assert b==620000+f+(0 if symbol in seen else dep)
            assert 10*b<=cash and b<=800000 and net==credit-b
            assert reason in [rule,'stop','end']
            if reason=='hold':assert s-e==96*3600
            if rule=='hold':assert s-e<=96*3600
            if reason=='channel':assert s%21600==3600
            if reason=='end':assert rule=='channel' and s==until-3600
            if reason=='stop':assert 100*credit<=85*b
            seen.add(symbol)
            prev=s
            cash+=net
            exits[reason]+=1
        diag=extra[key]
        assert p['fees']==p['sales']*f*2 and p['locked']==len(seen)*dep
        assert cash==p['cash']==diag['spendable']
        assert cash-p['best']==diag['without_best_fixed']
        assert exits['stop']==p['stops'] and p['positive']==sum(t[-1]>0 for t in p['ledger'])
        assert p['blocked']+p['sales']==diag['counts']['chosen']
        assert p['sales']==diag['counts']['entries']
        if period=='full' and omit=='none':
            tests=y['cases'][cost]
            assert sum(tests[rule])==cash-8000000 and sum(tests[rule+'_count'])==p['sales']
        allcases[key]={'ending_cash':cash,'sales':p['sales'],'reasons':dict(exits),'blocked':p['blocked'],
            'passive':p['passive'],'positive':p['positive'],'missing':int(p['unresolved']),
            'without_best':cash-p['best']}
    main=allcases['channel|full|standard|none']
    qualify=dict(closes=main['sales']>=100,cash=main['ending_cash']>8000000,
        passive=main['ending_cash']>max(main['passive'].values()),beats_timer=main['ending_cash']>allcases['hold|full|standard|none']['ending_cash'],
        omit_winner=main['without_best']>8000000,
        both_halves=all(allcases['channel|'+p+'|standard|none']['ending_cash']>8000000 for p in ('early','late')),
        stress=allcases['channel|full|stress|none']['ending_cash']>8000000,
        omit_any=all(allcases['channel|full|standard|'+sym]['ending_cash']>8000000 for sym in names),
        gap_free=all(v['missing']==0 for v in allcases.values()),new_evidence=False)
    return dict(checker=sha(Path(__file__)),inputs=PIN,paths=len(x),sales=sum(v['sales']for v in allcases.values()),
        full_wins=sum(v['ending_cash']>8000000 for k,v in allcases.items()if '|full|' in k),
        wins=sum(v['ending_cash']>8000000 for v in allcases.values()),qualified=all(qualify.values()),
        tests=qualify,fields=fields,monthly=monthly,results=allcases)

if __name__=='__main__':
    v=main()
    raw=(json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
    dest=HERE/'Reconciled.json'
    if not dest.exists():
        with dest.open('xb') as f:f.write(raw)
    assert dest.read_bytes()==raw
    print(sha(dest),{k:b for k,b in v.items()if k not in ('results','inputs')})
