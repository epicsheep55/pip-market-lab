"""Single-process replay restricted to the sealed PIP-47 archives and references."""
from collections import Counter,defaultdict
from contextlib import ExitStack
import csv
from datetime import datetime,UTC
import hashlib
import json
from pathlib import Path
import sys
from lock import HERE,OLD,freeze,need,sha,verify
from model import FEES,LIMIT,MODES,replay

KEY=('group','window','rule','scenario','omitted')


class Stream:
    def __init__(self,name,stack):
        self.path=HERE/(name+'.csv')
        self.out=None if self.path.exists() else stack.enter_context(self.path.open('xb'))
        self.writer=None
        self.hash=hashlib.sha256()
        self.rows=0

    def write(self,line):
        raw=line.encode('ascii')
        self.hash.update(raw)
        if self.out:
            self.out.write(raw)
        return len(line)

    def add(self,row):
        if self.writer is None:
            self.writer=csv.DictWriter(self,fieldnames=list(row),lineterminator='\n')
            self.writer.writeheader()
        need(self.writer.fieldnames==list(row),'field order')
        self.writer.writerow(row)
        self.rows+=1

    def proof(self):
        need(sha(self.path)==self.hash.hexdigest(),'output mismatch '+self.path.name)
        return dict(sha256=self.hash.hexdigest(),rows=self.rows)


def key(row):
    return tuple(row[k] for k in KEY)


def source_rows(table):
    with (OLD/'results'/(table+'.csv')).open(encoding='ascii',newline='') as f:
        for r in csv.DictReader(f):
            if r['window']=='full' or (r['scenario']=='standard' and not r.get('omitted')):
                yield r


def reference():
    cases={key(r):r for r in source_rows('cases')}
    trades=defaultdict(list)
    for t in source_rows('trades'):
        trades[key(t)].append(t)
    holds={(r['group'],r['window'],r['scenario'],r['reference']):r for r in source_rows('passive')}
    need(len(cases)==232 and len(holds)==176,'reference inventory')
    return cases,trades,holds


def same(a,b,fields):
    for k in fields:
        need(a[k]==('' if b[k] is None else str(b[k])),'prior disagreement '+k)


def match_original(previous,prefix,result,events,gaps):
    if previous['unpriced_at']:
        need(bool(gaps),'original interrupt')
        first=gaps[0]
        need(first['closed_before']==len(prefix) and first['cash']==int(previous['cash'])
             and first['first_gap']==int(previous['unpriced_at'])
             and first['entry']==int(previous['open_entry']) and first['symbol']==previous['open_symbol']
             and first['stake']==int(previous['open_stake'])
             and first['extensions']==int(previous['open_extensions']),'original exposure')
    else:
        need(not gaps and len(prefix)==len(events),'original priced')
        same(previous,result,('net','cash','sales','draw','raw','friction','extensions','wins','stops',
                              'without_sale','without_asset','without_month','disjoint'))
    need(len(prefix)==int(previous['sales']) and
         sum(t['net'] for t in events[:len(prefix)])==int(previous['closed_net']),'closed prefix')
    for before,now in zip(prefix,events):
        same(before,now,('decision','symbol','entry','exit','reason','stake','ratio','paid','received',
                         'raw','net','friction','cash','duration','extensions'))


def evaluate(group,paths,holds):
    def get(mode='base',rule='renew',scenario='standard',omitted=''):
        return paths[mode,rule,scenario,omitted]
    r=get()
    n=r['net']
    omit=[p['net'] for (mode,rule,cost,name),p in paths.items()
          if mode=='base' and rule=='renew' and cost=='standard' and name]
    need(len(omit)==7,'exclusion count')
    def better(value,ref=0):
        return None if value is None or ref is None else value>ref
    alternative={m:get(m)['net'] for m in ('severe','timer','loss')}
    charges={k:get(scenario=k)['net'] for k in ('stress','sale15','lower')}
    hold={k:holds['standard',k]['net'] for k in ('btc','first')}
    worst=min(omit) if None not in omit else None
    checks=dict(priced_100=r['sales']>=100,renewed=r['extensions']>0,
                beat_cash=better(n),beat_fixed=better(n,get(rule='fixed')['net']),
                beat_timer=better(n,alternative['timer']),positive_stress=better(charges['stress']),
                positive_sale15=better(charges['sale15']),positive_severe=better(alternative['severe']),
                drop_sale=better(r['without_sale']),drop_asset=better(r['without_asset']),
                drop_month=better(r['without_month']),all_omissions=better(worst))
    return dict(group=group,base=n,base_sales=r['sales'],base_forced=r['forced'],
                fixed=get(rule='fixed')['net'],**alternative,**charges,
                strict_btc=hold['btc'],strict_first=hold['first'],
                worst_omission=worst,positive_omissions=sum(better(v) is True for v in omit),
                unknown_omissions=omit.count(None),**checks,
                failed='|'.join(k for k,v in checks.items() if v is False),
                unknown='|'.join(k for k,v in checks.items() if v is None),
                conditional_pass=all(checks.values()),survives_loss=better(alternative['loss']),
                above_btc=better(n,hold['btc']),above_first=better(n,hold['first']))


def main():
    lock=freeze()
    begin=datetime.now(UTC).isoformat()
    # Only import this immutable reader after validating the source chain.
    sys.path.insert(0,str(OLD))
    try:
        import markets
    finally:
        sys.path.pop(0)
    need(Path(markets.__file__)==OLD/'markets.py' and markets.engine.COSTS==FEES,'reader identity')
    original=json.loads((OLD/'results/Receipt.json').read_bytes())['sealed']
    prior,trades,passive=reference()
    controls=Counter()
    checked=set()
    with ExitStack() as stack:
        out={t:Stream(t,stack) for t in ('cases','events','gaps','passive','screen')}
        for group in ('earlier','legacy'):
            x=markets.History(group)
            meta=original['groups'][group]
            need(hashlib.sha256(x.buf).hexdigest()==meta['tape_sha256']
                 and list(x.symbols)==meta['symbols'],'archived tape mismatch')
            for window,left,right in markets.windows(group):
                a,b=x.index(left),x.index(right)
                full=window=='full'
                paths,holds={},{}
                for scenario,case in FEES.items():
                    if not full and scenario!='standard':
                        continue
                    arms=[('fixed',None),('renew',None)]+([('renew',j) for j in range(7)] if full else [])
                    for rule,j in arms:
                        name=x.symbols[j] if j is not None else ''
                        label=dict(group=group,window=window,rule=rule,scenario=scenario,omitted=name)
                        ident=key(label)
                        previous=prior[ident]
                        for mode in MODES:
                            r,events,gaps,first=replay(x,a,b,rule,scenario,mode,j)
                            paths[mode,rule,scenario,name]=r
                            header=dict(mode=mode,**label)
                            match_original(previous,trades[ident],r,events,gaps)
                            if ident not in checked:
                                checked.add(ident)
                                controls['original_cases']+=1
                                controls['original_sales']+=len(trades[ident])
                                controls['original_unresolved']+=int(bool(previous['unpriced_at']))
                            controls['mode_checks']+=1
                            out['cases'].add(dict(**header,start=left,end=right,
                                                  original_gap=previous['unpriced_at'],
                                                  original_net=previous['net'],**r))
                            for event in events:
                                out['events'].add(dict(**header,**event))
                            for gap in gaps:
                                out['gaps'].add(dict(**header,**gap))
                            if rule=='renew' and not name and mode=='base':
                                btc=x.symbols.index('BTCUSDT')
                                h=markets.engine.passive(x,a+1,b-1,btc,LIMIT,case)
                                hp=markets.engine.passive(x,first[0],b-1,first[1],first[2],case) if first else dict.fromkeys(h)
                                for ref,row in (('btc',h),('first',hp)):
                                    old=passive[group,window,scenario,ref]
                                    same(old,row,row.keys())
                                    holds[scenario,ref]=row
                                    out['passive'].add(dict(group=group,window=window,scenario=scenario,
                                                            reference=ref,**row))
                    if not full:
                        need(len(paths)==8,'reset count')
                if full:
                    need(len(paths)==144,'continuous count')
                    out['screen'].add(evaluate(group,paths,holds))
            del x
    need(set(prior)==checked and controls['mode_checks']==928 and out['passive'].rows==176,'counts')
    need(freeze()==lock,'source changed')
    proof=dict(source=lock,controls=dict(controls),files={k+'.csv':t.proof() for k,t in out.items()})
    print(begin,verify('Receipt.json',proof,create=True),proof)


if __name__=='__main__':
    main()
