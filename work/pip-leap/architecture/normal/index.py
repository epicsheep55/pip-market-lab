from common import *
def extract(rawdata,from_ids):
    if from_ids:
        need(type(rawdata)is list)
        rows=rawdata
    else:
        need(type(rawdata)is dict)
        rows=rawdata['tokens'];need(type(rows)is list)
    by={k:[]for k in COINS}
    for t in rows:
        if type(t)is not dict:continue
        sym=text(t.get('symbol')).upper()
        if sym not in by:continue
        if from_ids:
            platform=t.get('platforms')
            if type(platform)is not dict or 'solana'not in platform:continue
            address=platform['solana'];index=t.get('id');dec=None
        else:
            address=t.get('address');dec=t.get('decimals')
            ex=t.get('extensions')
            index=ex.get('coingeckoId') if type(ex)is dict else None
            if 'coingeckoId'in t:
                if index is not None and index!=t['coingeckoId']:index=''
                else:index=t['coingeckoId']
        same_name=name(t.get('name'))==name(COINS[sym][1])
        same_id=index==COINS[sym][0]
        if same_id or (index is None and same_name):
            ok=bool(addr(address)and address not in (U,W)and (from_ids or uint(dec,18)))
            by[sym].append((address,dec,'id' if same_id else'name')if ok else None)
    out={}
    for sym,hits in by.items():
        key='missing' if not hits else ('ambiguous'if len(hits)!=1 else 'invalid'if hits[0]is None else 'ok')
        out[sym]=dict(state=key)
        if key=='ok':
            a,d,v=hits[0]
            out[sym].update(mint=a,decimals=d,match=v)
    freq=Counter(k['mint']for k in out.values()if k['state']=='ok')
    for sym,d in out.items():
        if d['state']=='ok' and freq[d['mint']]!=1:out[sym]=dict(state='duplicate')
    return out
def combine(indices,other):
    ans={}
    for sym,d in indices.items():
        if d['state']!='ok':ans[sym]=d;continue
        if other is not None:
            o=other[sym]
            if o['state']!='ok' or o['mint']!=d['mint']:
                ans[sym]=dict(state='id conflict'if o['state']=='ok'else'id unknown');continue
        ans[sym]=dict(d,confirmed_id=other is not None)
    return ans
def jupiter(index,rows):
    need(type(rows)is list)
    out={}
    for sym,d in index.items():
        if d['state']!='ok':out[sym]=d;continue
        matches=[m for m in rows if type(m)is dict and m.get('id')==d['mint']]
        k='missing'if not matches else'conflict'
        if len(matches)==1:
            r=matches[0]
            if text(r.get('symbol')).upper()==sym and uint(r.get('decimals'),18)and r['decimals']==d['decimals']:
                k='checked' if r.get('isVerified')is True else'unverified'
        out[sym]=dict(d,state=k)
    return out
def freeze():
    x={k:sha(raw(HERE/k))for k in ['common.py','index.py','Plan.md','test_index.py']}
    need(not OUT.exists());OUT.mkdir()
    print('index rules',save(OUT/'index_rules.json',dict(code=x,at=time.time())))
def run(pin):
    b=raw(OUT/'index_rules.json')
    need(sha(b)==pin and all(sha(raw(HERE/k))==h for k,h in read(b)['code'].items()))
    safe()
    def get(step,*args):
        path=OUT/(step+'.json')
        need(not path.exists())
        save(OUT/('start-'+step+'.json'),dict(study=pin,at=time.time()))
        meta,data=request(step,mints=args)
        result=None
        if data is not None:
            try:
                result=jupiter(known,data)if step=='jup'else extract(data,step=='ids')
            except (KeyError,ValueError,TypeError,OverflowError):meta['status']='parse'
        h=save(path,dict(study=pin,meta=meta,results=result))
        print(step,meta['status'],h,Counter(row['state']for row in result.values())if result else None)
        return meta['status'],result
    flag,base=get('coins')
    if base is None:return
    ids=None
    if any(v.get('match')=='name' for v in base.values()):
        time.sleep(5)
        code,ids=get('ids')
        if code in ('401','403','418','429','451'):print('No more calls to CoinGecko')
    known=combine(base,ids)
    mints=[k['mint'] for k in known.values()if k['state']=='ok']
    if not mints:return
    time.sleep(4)
    code,values=get('jup',*mints)
    if values:print({s:d['state']for s,d in values.items()})
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif len(sys.argv)==3 and sys.argv[1]=='read':run(sys.argv[2])
    else:raise SystemExit(2)
