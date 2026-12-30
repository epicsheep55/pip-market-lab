"""Use only nine already named symbols, a prior close and the current budget to screen the vote."""
from collections import Counter,defaultdict
from pathlib import Path
import sys
N=Path(__file__).resolve().parent
sys.path.insert(0,str(N.parent/'continuation'))
from day import *
sys.path.insert(0,str(HERE/'lookup'))
import index as prior
assert prior.HERE==HERE/'lookup'
def match():
    assert hashed(HERE2/'Agreement.json')=='4352f1fad4c9fa19863d510790f8ad9ba70ee2d7384eaa03c4cd6319b698b7d6'
    assert hashed(HERE2/'Missing-agreement.json')=='4ededfd75edc1cf47b7312b2c9037189c600852a5ad6f5a5079fcedb87b861c5'
    assert hashed(HERE2/'Missing-receipt.json')==data(HERE2/'Missing-agreement.json')['first']
    assert hashed(HERE2/'Receipt.json')==data(HERE2/'Agreement.json')['operator']
    for k in ('Receipt.json','Missing-receipt.json'):
        for name,h in data(HERE2/k)['files'].items():assert hashed(HERE2/name)==h
    assert hashed(HERE2/'Inputs.json')==data(HERE2/'Receipt.json')['seal']
    assert frozen()==data(HERE2/'Inputs.json')['frozen']
    assert hashed(HERE/'lookup/Catalog.json')=='f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044'
    assert hashed(HERE/'lookup/index.py')==data(HERE/'lookup/Catalog.json')['checker']
    assert hashed(DIR/'Earlier.csv')==data(DIR/'Inputs.json')['predictions']
    return {q.relative_to(HERE).as_posix():hashed(q)for q in (
        HERE2/'Agreement.json',HERE2/'Missing-agreement.json',N/'Plan.md',N/'prepare_cost.py',
        HERE/'lookup/Catalog.json',DIR/'Earlier.csv',HERE/'Nominations.csv',DIR/'Choices.csv',N/'eligibility.py')}
def read_votes():
    original=nominations()
    out={}
    for p,file in [('early',DIR/'Earlier.csv'),('later',HERE/'Nominations.csv')]:
        mat=raw(file)
        methods=[WEEK,*sorted(t for t in mat if t.startswith('ideas/'))]
        assert len(methods)==9
        for t in calendar(PERIODS[p]):
            symbols=tuple(mat[n][t]for n in methods)
            assert select(symbols[0],list(symbols[1:]))[1]==original[p,v.epoch(t)]
            out[p,v.epoch(t)]=symbols
    assert out.keys()==original.keys()
    return original,out
def choose(symbols,allowed):
    count=Counter(s for s in symbols if s and s in allowed)
    best=max(count.values(),default=0)
    leaders=[s for s in count if count[s]==best and best>=2]
    return leaders[0] if len(leaders)==1 else ''
def tests():
    seq=['SOL','ZEC','ZEC','ETH','SOL','ZEC','BTC','','']
    assert choose(seq,{'ZEC','SOL','ETH'})=='ZEC'
    assert choose(seq,{'SOL','ETH'})=='SOL'
    assert choose(seq,{'BTC','ETH'})==''
    assert not choose(seq,set())
    seq[0]='ETH'
    seq[4]='ETH'
    assert not choose(seq,{'ETH','ZEC'})
    assert choose(seq,{'ZEC'})=='ZEC'
    assert choose(seq,{'ETH'})=='ETH'
    print('seven checks passed')
def markets():
    full,rules,_,_=module['inputs']()
    tape,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    early=history.slice_market(tape,*EARLY,v)
    return dict(early=early,later=full),rules
def shortlist(symbols,cash,closes,rules,extra):
    valid=set()
    for s in set(symbols)-{''}:
        if module['fit'](cash,closes[s],rules[s],extra)is not None:valid.add(s)
    return choose(symbols,valid),sorted(valid)
def decision_file(seq,name):
    return ('rule,decision_utc,symbol\n'+''.join(f'{name},{stamp},{symbol}\n'for stamp,symbol in seq)).encode('ascii')
def ledger_control():
    events={}
    for r in rows(HERE2/'Reviews.csv'):
        if r['period']=='recent'and r['symbol']=='ZEC'and r['micro']=='0':
            events[r['decision']]=r['state']
    assert Counter(events.values())==Counter({'busy':38,'close':62,'closed':3})
    return events
def run(save,pin):
    assert hashed(N/'Inputs-b.json')==pin and data(N/'Inputs-b.json')==match()
    original,votes=read_votes()
    pre=ledger_control()
    markets2,rules=markets()
    check_lot=runpy.run_path(str(N/'eligibility.py'))['check_lot']
    output,failures=[],[]
    summary={}
    for p,book in markets2.items():
        samples={}
        for m in FEES:
            extra=D(m)/1000000
            counts=Counter()
            seq=[]
            for d in range(*PERIODS[p],6*v.H):
                stamp=v.iso(d)
                key=(p,d)
                guesses=votes[key]
                old=original[key]
                assert old==choose(guesses,v.TICKERS)
                close={s:book[s][d-v.H].c for s in set(guesses)-{''}}
                elected,ok=shortlist(guesses,D(8),close,rules,extra)
                assert not elected or guesses.count(elected)>=2
                assert not old or old not in ok or old==elected
                if old!=elected:
                    counts['changed']+=1
                    counts['new' if not old else 'lost' if not elected else 'alternate']+=1
                counts['nominated']+=bool(elected)
                output.append(dict(period=p,micro=m,decision=stamp,initial=old,chosen=elected,eligible='|'.join(ok)))
                seq.append((stamp,elected))
                if p=='later' and m==0 and stamp in pre and pre[stamp]!='busy':
                    assert old=='ZEC'
                    rec=check_lot(close['ZEC'],rules['ZEC'],TICKET)
                    assert rec['ok']==('ZEC'in ok)==(pre[stamp]=='closed')
                    failures.append(dict(decision=stamp,state=pre[stamp],prior_close=close['ZEC'],**rec,new_choice=elected))
            assert counts['changed']==counts['new']+counts['lost']+counts['alternate']
            name='afford_'+str(m)
            samples[name]=decision_file(seq,name)
            summary[p+'|'+str(m)]=dict(counts,full=sha(','.join(x[1]for x in seq).encode('ascii')))
        # Cross-fee similarity lets the operator route the comparison to one reviewer.
        # Results never cross fee settings. One case per fee is queried for prior studies below.
        batch=prior.c.combine(prior.dataset(p,'new'),samples.values())
        overlap=prior.c.review.pairs(batch,{})
        for m in FEES:
            name='afford_'+str(m)
            entry=summary[p+'|'+str(m)]
            entry['fee_neighbour']=overlap[name]['related']
            found={}
            for kind in ('daily','continuation'):
                report=prior.check(p,'all',m,kind,[samples[name]])[name]
                assert entry['full']==report['fingerprint']
                found[kind]={'exact':report['exact'],'references':report['references'],'similar':report['related']}
            entry['prior']=found
    assert len(failures)==65 and len(output)==7168
    assert all(not t['references']for q in summary.values() for t in q['prior'].values()),'prior match, review terms before proceeding'
    explanations=Counter(r['explanation']for r in failures)
    rec=dict(inputs=pin,decisions=summary,eligible_zec=len(failures),outcomes=dict(explanations),outputs={
        k:keep(N/k,table(items),save)for k,items in [('Choices.csv',output),('Zec.csv',failures)]})
    print(keep(N/'Nominations.json',pack(rec),save),dict(explanations),Counter(r['new_choice']for r in failures))
    for k,value in summary.items():
        print(k,{a:b for a,b in value.items() if a not in ('prior','fee_neighbour')},value['fee_neighbour'],value['prior']['daily'])
if __name__=='__main__':
    op,*rest=sys.argv[1:]
    tests()
    if op=='seal':print(keep(N/'Inputs-b.json',pack(match()),True))
    elif op in ('save','verify'):run(op=='save',*rest)
    else:raise SystemExit('seal, save, verify')
