"""Check the token quantity at the first same-market observation. Offline, no repricing."""
import sys
import native as n
import morning as am
import follow_prices as f
from native import ok


def first(s,tape,minutes,through):
    target=s['t']+minutes*60
    stop=min(target+390,through,f.CLOSE)
    seen=next((p for p in tape if p['good'] and p['pool']==s['pool'] and p['token']==s['tag']
               and target<=p['obs']<=target+300 and p['obs']<=p['t']<=stop),None)
    move=f.follow(s,tape,minutes,through)
    if seen is None:
        ok(move in ('missing','waiting'),'unexpected market price')
        return move
    ok(move==seen['p']/s['price']-1,'different follow-up')
    return seen


def units(candidate):
    if candidate.quote_full is not True or candidate.quote_status!='verified':
        return None
    ok(candidate.quote_pool==candidate.pair and candidate.quote_mint_in_scope==candidate.mint and
       all(type(q) is int and 0<q<2**64 for q in (candidate.tokens_quote_raw,candidate.return_quote_raw)),
       'inconsistent resale preview')
    return candidate.tokens_quote_raw


def compare(original,later):
    if type(later) is str:
        return {'missing':'No price','waiting':'Pending'}[later]
    if original is None:
        return 'No initial size'
    if later is None:
        return 'No resale preview'
    return 'Same quantity' if original==later else 'Different quantity'


def events(j):
    packet=n.read(f'replay-{j}.json')
    quotes=n.read(f'follow-prices-{j}.json')
    ok(quotes['dependencies']==f.dependencies(j),'quote version')
    tape=packet['rows']
    out=[]
    for s in quotes['rows']:
        if not am.START<=s['t']<f.END or s['cohort']!='full':continue
        origin,=[x for x in tape if x['cycle']==s['cycle'] and x['digest']==s['hash']]
        ok(origin['good'] and origin['real'] and origin['pool']==s['pool'] and origin['token']==s['tag']
           and s['price']==origin['p'] and s['t']==origin['t'],'initial preview')
        out.append([origin]+[first(s,tape,v,packet['through']) for v in (15,60)])
    return out


def inputs(j):
    return n.hashes(['receipt_match.py','test_receipt_match.py','ReceiptMatch.md',
                     'follow_prices.py',f'follow-prices-{j}.json',f'replay-{j}.json'])


def key(x):
    return x['cycle'],x['digest'],x['t']


def capture(j):
    from capture import STATE,journal,evidence
    ok(j in (3,4),'unsupported interval')
    batches=events(j)
    need={key(x):x for seq in batches for x in seq if isinstance(x,dict)}
    seen={}
    if need:
        for r in journal(STATE,min(x['t'] for x in need.values())-1):
            k=(r['cycle'],r['evidence_hash'],r['at'])
            if k not in need:continue
            point=need[k]
            c=evidence(r)
            ok(k not in seen and point['p']==c.price and point['obs']==c.observed_at and
               point['pool']==f.p.pool_key(c),'observation identity')
            seen[k]=units(c)
    ok(seen.keys()==need.keys(),'missing historical observation')
    out=[dict(cycle=k[0],digest=k[1],t=k[2],units=q) for k,q in sorted(seen.items())]
    print(n.write(f'receipt-match-{j}.json',dict(inputs=inputs(j),rows=out)))
    print([(k[0],v) for k,v in read(j).items()])


def read(j):
    doc=n.read(f'receipt-match-{j}.json')
    data={key(x):x['units'] for x in doc['rows']}
    batches=events(j)
    ok(len(data)==len(doc['rows']) and doc['inputs']==inputs(j) and
       set(data)=={key(x) for seq in batches for x in seq if isinstance(x,dict)} and
       all(x is None or type(x)is int and 0<x<2**64 for x in data.values()),'comparison changed')
    return {key(a):[compare(data[key(a)],x if isinstance(x,str) else data[key(x)]) for x in (b,c)]
            for a,b,c in batches}


if __name__=='__main__':capture(int(sys.argv[1]))
