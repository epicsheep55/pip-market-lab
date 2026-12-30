"""Price field sensitivity on completed archived public flags. Real anchors, artificial perturbations."""
from ballot_tick import *
QA=DIR.parents[2]/'pip-market-qa'
OLD=DIR.parent/'packet-results.json'
META={'bid_usd':'bid_size','ask_usd':'ask_size','minimum':'min_order'}
def from_row(x):
    return spot.Spot(**{k:x[META.get(k,k)]for k in spot.Spot.__dataclass_fields__})
def retained():
    confirm()
    hashes=dict(local.uns(OLD.read_bytes())['sources'])
    flags=[];collection=[];cov=Counter();hist=defaultdict(list)
    for i in range(18):
        filename=f'sample-{i:02d}.json'
        path=QA/filename
        check(path.resolve()==path)
        b=path.read_bytes()
        check(digest(b)==hashes[filename]);packet=local.uns(b)
        src=[x for g in packet['teams']for x in g['rows']if x['votes']]
        index={x['symbol']:from_row(x)for x in src}
        check(len(index)==len(src) and not packet['faults'])
        now=packet['as_of']
        for r in src:
            cov['rows']+=1
            current=index[r['symbol']];team=r['team']
            entry=dict(sample=i,as_of=now,team=team,symbol=current.symbol,passed=r['passed'],yes=r['yes'],price=r['price'])
            collection.append(entry)
            if r['waiting']:
                entry['outcome']='incomplete';cov['wait']+=1;continue
            cov['complete']+=1
            if r['passed']:
                flags.append(entry);cov['passed']+=1
            if r['vetoes']:
                entry['outcome']='veto';cov['veto']+=1;continue
            if r['yes']<9:
                entry['outcome']='less_than_nine';cov['lower']+=1;continue
            try:
                btc=index.get('BTC'+current.quote)
                strict(btc is not None,'no_reference')
                prior,conflict=anchors(hist[current.symbol],current,now)
                strict(not conflict,'same_stamp')
                x=bits(panel.evaluate(current,team,btc,prior,now))
                strict(x==bits(r),'different_vote')
                strict(panel.observed_moves(prior,current)==(r['pct5'],r['pct15']),'different_history')
                entry['pattern']=x.mask
                for key,levels in [('bp',(float(D(str(current.price))*D('.9999')),float(D(str(current.price))*D('1.0001')))),
                                   ('edges',(current.bid,current.ask))]:
                    if not(current.low<current.price<current.high and current.low<=levels[0]<levels[1]<=current.high):
                        entry[key]=None;continue
                    y=[]
                    for p in levels:
                        alt=replace(current,price=p)
                        point=bits(panel.evaluate(alt,team,alt if current.base=='BTC'else btc,prior,now))
                        y.append(point)
                    entry[key]=dict(prices=levels,score=[z.yes for z in y],outcome=[z.passed for z in y],
                                  changes=[[k for k,u,v in zip(panel.AGENTS,x.mask,z.mask)if u!=v]for z in y])
                entry['outcome']='matched';cov['matched']+=1
            except Unsupported as err:
                entry['outcome']=str(err)
                cov[str(err)]+=1
        for s in index.values():
            hist[s.symbol].append((now,s.at,s.price,s.bid,s.ask))
    def tally(ls,key,ref):
        supported=[x for x in ls if x.get(key)]
        changed=[x for x in supported if any(j!=ref for j in x[key]['outcome'])]
        return dict(total=len(ls),matched=sum(r['outcome']=='matched'for r in ls),supported=len(supported),
                changed=len(changed),symbols=len(set(x['symbol']for x in changed)),starts=len(set(x['sample']for x in changed)),
                any_ballot=sum(any(x[key]['changes'])for x in supported),
                max_changed=max((len(q)for x in supported for q in x[key]['changes']),default=None))
    by={}
    for key in ('bp','edges'):
        by[key]=dict(flags=tally(flags,key,True),ten=tally([x for x in flags if x['yes']==10],key,True),
                     nine=tally([x for x in collection if x['yes']==9 and x['outcome']not in ('incomplete','veto')],key,False))
    return dict(overall=dict(cov),coverage=by,source_hashes=hashes,flags=flags,near=[x for x in collection if x['yes']==9 and x['outcome']not in ('veto','incomplete')])
if __name__=='__main__':
    v=retained()
    check(v['overall']['passed']==len(v['flags'])==31)
    print(v['overall'])
    for k,l in v['coverage'].items():print(k,l)
    print([(r['sample'],r['symbol'],r['yes'],r['bp']['score'])for r in v['flags'] if r.get('bp')and not all(r['bp']['outcome'])][:16])
    target=DIR/'old-sensitivity.json'
    if target.exists():check(target.read_bytes()==J(v))
    else:record(target,J(v))
