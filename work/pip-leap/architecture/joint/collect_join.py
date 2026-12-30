"""Recover a bounded B-only aggregate join. No raw events leave this process."""
from pathlib import Path
import json,hashlib,sys
from joined import *
D=Path(__file__).resolve().parent
ROOT=D.parent
PINS={
 'ticket/screen.py':'e8abe83024b5fa8eb06781c980b1bbdcc5b1bef7f0a11e7c26dd9557ae8270e8',
 'ticket/boundary.py':'c2df174c3bc1c47a16b319f7273b9b39e087932e3bc4e30a3a6c11df5ae6fdf8',
 'ticket/Ticket.json':'9dbf2adaab5e4dc67db77022bc576e35d9d1ee9f3676179be171d861dbff883c',
 'route_review/Support.json':'bd00baf0818b46774ceae2b65302bbeebe4500bc86fab9292ab069feab4e7aaa',
 'route_review/support-b.json':'66852f8e4fe7d17ceab4bde01f00fdffd13837818133b51dbd5499a5f60ae989',
 'route_review/detail-b.json':'78df95f13906d2852206fcc2ee0c6d289858bc507e17c57e1d336ea29ad18ddc',
 'ticket/ticket-b.json':'e5bde9652915dcfd00307e89c40061cb83af87cee48cc00a712600f97619ea0e',
 'joint/Plan.md':'b3e8cceecceca39abff309d963d7993989140115315cbb22a2541b5b8e8b165c'}
def digest(p):
    need(p.is_file() and p.resolve()==p,'path')
    return hashlib.sha256(p.read_bytes()).hexdigest()
def gather():
    for n,h in PINS.items():need(digest(ROOT/n)==h,n)
    sys.path.insert(0,str(ROOT/'ticket'))
    import screen as t
    import boundary
    v=t.v
    s=t.s
    ref=t.ref
    need(Path(t.__file__).resolve()==ROOT/'ticket/screen.py','import')
    need(t.inputs()==json.loads((ROOT/'ticket/Ticket.json').read_bytes())['files'],'sizing')
    need(s.sources()==json.loads((ROOT/'route_review/Support.json').read_bytes())['files'],'support')
    need(s.issue.inputs()==json.loads((s.HOME/'Extra.json').read_bytes())['files'],'reasons')
    need(s.main.design()==json.loads((s.HOME/'Rules.json').read_bytes())['files'],'cohorts')
    left,end,_,warm=v.ready_for('b',s.VETO)
    need(left==1798345500 and end==1798383900,'clock')
    baseline=json.loads((s.HOME/'support-b.json').read_bytes())['groups']
    detail=json.loads((s.HOME/'detail-b.json').read_bytes())['counts']
    ticket=json.loads((ROOT/'ticket/ticket-b.json').read_bytes())
    rows,issues,reasons=t.main.sample(left,end)
    need(v.encode(ref.countrows(rows,left,end))==v.encode(warm['stats']),'source rolled or changed')
    need(t.issue.summarize(rows,reasons)==detail,'reasons')
    need(s.categorize(rows,reasons,warm['stats'],end)==baseline,'reconstruct')
    need(len(rows)==2730==ticket['total'],'denominator')
    by_market,clash=s.pairs(rows)
    groups={g:{}for g in s.G}
    seen=set();history=defaultdict(list)
    for r in rows:
        c=r.coin
        if ref.warning(c):seen.add(c.mint)
        k=ref.identity(c)if ref.usable_time(r)else None
        trail=[]if k is None else [row for row in history[k]if r.at-row.at<=3600]
        bits,_,num=ref.signals(r,trail,c.mint in seen)
        if k is not None:history[k]=trail+[r]
        if not bits['through_holder']:continue
        g='aligned' if num>=2 else 'comparison'
        idx=(r.at,c.mint)
        need(idx not in groups[g],'duplicate cannot join')
        groups[g][idx]=r
    final={}
    for g,members in groups.items():
        refinfo=baseline[g];ep=refinfo['episodes']
        need(len(members)==refinfo['reviews'],'size')
        kept=list(keep(members))
        need(len(kept)==ep['kept'],'kept')
        entries=[]
        check=Counter()
        for idx in kept:
            r=members[idx]
            c=r.coin
            key=(r.cycle,c.mint)
            prior=reasons[key]
            reason=s.issue.status(r.signals,c,prior|dict(at=r.at))
            need(reason in refinfo['route']['all'],'label')
            delivered=s.later(r,end,by_market,clash)
            future=((z.at,z.coin.observed_at,z.cycle>r.cycle,True,(z.cycle,z.coin.mint)in clash,z.coin.price)
                          for z in by_market[ref.identity(c)])if s.mark(r)else ()
            label,move=movement(r.at,c.price,s.mark(r),key in clash,end,future)
            need((label,move)==delivered,'price matching')
            check[label]+=1
            if label=='time':continue
            try:raw=boundary.dollars(prior.get('amount'))
            except (TypeError,ValueError,ArithmeticError):raw=None
            if reason in COMPLETE:need(c.entry_quote_raw==raw and raw is not None,'entry amount')
            planned,_=t.amounts(c)
            entries.append(Entry(reason,label,move,raw,planned))
        need(dict(check)==ep['status'],'paired observations')
        need(s.statistics([q.move for q in entries if q.status=='seen'],len(entries))==ep['price'],'price changes')
        need(not any(z.reason in ('accepted','other_complete')for z in entries),'unexpected opening')
        all_reasons=refinfo['route']['all']
        final[g]=dict(reviews=len(members),kept=len(kept),time=check['time'],mints=refinfo['mints'],
             complete=sum(all_reasons.get(k,{}).get('checks',0) for k in COMPLETE),
             sources={k:v['checks']for k,v in all_reasons.items()},**grouped(entries))
    return dict(sample='b',from_utc=left,end_utc=end,public_reviews=len(rows),sources=PINS,
               code={k:digest(D/k)for k in ('joined.py','collect_join.py')},cohorts=final)
def collect():
    ans=gather()
    path=D/'Join.json'
    raw=(json.dumps(ans,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))+'\n').encode()
    if not path.exists():
        need(path.resolve()==path and not path.is_symlink(),'output')
        with path.open('xb')as f:f.write(raw)
    need(path.read_bytes()==raw,'join changed')
    print(digest(path))
    for k,a in ans['cohorts'].items():
        for z,x in a['groups'].items():print(k,z,x['eligible'],x['known'],x['positive'],x['over175'],x['pct'],x['reference'])
if __name__=='__main__':collect()
