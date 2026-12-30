"""One audit for the 33-person assignment. Replays only isolated, previously reviewed team verifiers."""
from pathlib import Path
from decimal import Decimal as D
import csv,hashlib,io,json,re,runpy,subprocess,sys
from urllib.parse import quote,unquote,urlsplit

H=Path(__file__).resolve().parent
BASE=H.parent
LAB=BASE.parent
ROOT=LAB.parents[1]
PREV=LAB/'relay128'
ARC=PREV/'ideas'
def need(c,msg):
    if not c:raise ValueError(msg)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def readjson(file):
    return json.loads(file.read_bytes())
def table(file):
    return list(csv.DictReader(io.StringIO(file.read_text(encoding="utf-8-sig"))))
def ledger():
    # Use pre-existing signed summaries and the separately derived attribution. No pricing.
    evidence=readjson(BASE/'evidence50/Result.json')
    need(evidence['existing_score']==[[1,4],[0,1],[0,1],[0,100],[0,4],None] and evidence['fresh_sales']==0,'score')
    original=table(ARC/'Accounts.csv')
    need(len(original)==8 and sum(int(v['sales'])for v in original)==564,'ledger')
    need(all(v['missing']==v['unresolved']=='0' for v in original),'incomplete')
    cases={(v['window'],int(v['micro']),v['feed']):v for v in original}
    bridge=table(BASE/'ideas/residual/Bridge.csv')
    costs=readjson(BASE/'costs/Result.json')
    events=readjson(BASE/'execution/Result.json')['lead']['kucoin_less_binance']
    need(len(bridge)==20 and len(events)==2 and len(costs['pairs'])==4,'incomplete explanations')
    out=[]
    for c in costs['pairs']:
        w,m=c['window'],int(c['micro'])
        k,b=[cases[w,m,s] for s in ('kucoin','binance')]
        gap=D(k['cash'])-D(b['cash'])
        q={r['group']:r for r in bridge if r['window']==w and int(r['micro'])==m}
        need(len(q)==5 and sum(D(v['delta']) for v in q.values())==gap,'attribution')
        for label in ['gross','cost','cash']:need(100*(D(k[label])-D(b[label]))==D(c[label]),'units '+label)
        need((D(c['gross'])-D(c['cost']))==100*gap,'cost attribution')
        need(D(c['cost'])>0,'fees explain lead')
        for feed,row in [('kucoin',k),('binance',b)]:
            need(sum(int(r[feed+'_count']) for r in q.values())==int(row['sales']),'order count')
        only=sum(D(q[name+'_only']['delta']) for name in ('kucoin','binance'))
        n=sum(int(q[name+'_only']['decisions']) for name in ('kucoin','binance'))
        need(n==(78 if w=='full' else 16),'one side')
        d=q['same_coin_different_hold']
        need(d['decisions']=='1' and D(d['delta'])==D('0.005468031'),'switched BNB')
        r=dict(window=w,extra_per_side_micro_usd=m,cash_gap_usd=str(gap),different_holds_usd=d['delta'],one_sided_count=n,
               one_sided_pct=str(round(100*only/gap,2)),different_cost_usd=str(D(c['cost'])/100))
        if w=='full':
            e,=[x for x in events if x['extra_micro_per_side']==m]
            need(D(e['closing_gap'])==gap and round(100*D(e['event_gap'])/gap,2)==D(e['fraction_percent']),'event')
            r.update(october_zec_pct=e['fraction_percent'],other_same_plan_gap_usd=str(D(q['same_coin_same_hold']['delta'])-D(e['event_gap'])))
        out.append(r)
    need(len({(r['window'],r['extra_per_side_micro_usd'])for r in out})==4,'duplicate result')
    return out
def inspect():
    roster=readjson(H/'Roster.json')
    old=readjson(PREV/'operator/Launch.json')
    owners={k['lead']:set([k['lead'],*k['specialists']]) for k in old['teams']}
    need(sum(map(len,owners.values()))==128 and len(roster['teams'])==11,'bad team list')
    need(roster['only_roadmap_owner']=='evidence50' and roster['limit']==33 and not roster['operator_included'],'scope')
    words=runpy.run_path(str(PREV/'operator/separation.py'))
    def link(label,p):return '['+label+'](../'+quote(p.relative_to(BASE).as_posix())+')'
    report=['# The 33 returning agents','','The [assignment record](Roster.json) records 11 leads, 11 specialists and 11 critics. The other 95 from the earlier review were left inactive. The operator and market voters are excluded. Evidence owns the only roadmap. These are completed assignments, not a live worker count.','','[Review](Report.md) · [Source list](../Brief.md) · [Previous assignment audit](../../relay128/operator/Report.md)','','| Team and result | Lead | Specialist | Critic |','|---|---|---|']
    rows=[];pins={};seen=set()
    for i,t in enumerate(roster['teams']):
        k=t['lead'];p=BASE/k
        intended=[k,t['specialist'],t['critic']]
        need(k not in seen and t['task']==448+i and t['critic']=='critic' and set(intended)<=owners[k],'unexpected team')
        seen.add(k)
        roles=readjson(p/'Owners.json')
        need(len(roles)==3 and {v['id'] for v in roles}==set(intended),'substitution in '+k)
        proof=[]
        for z in intended:
            v,=[x for x in roles if x['id']==z]
            f=words['INV']['safe_file'](p,v['file'])
            rel=f.relative_to(p)
            if z!=k:need(rel.parts[0]==z,'writer scope')
            data=f.read_bytes()
            need(len(data.strip())>=20,'empty proof')
            value=words['normal'](f,data.decode('utf-8-sig'))
            rows.append(dict(agent=k if z==k else k+'/'+z,task=words['space'](v['task']),file=f.relative_to(BASE).as_posix(),
                             sha256=sha(f),normalized=words['digest'](value)))
            proof.append(link('Lead' if z==k else z.replace('_',' '),f))
        pins[k]={f:sha(p/f)for f in ('Owners.json','Review.md','verify.py')}
        report.append('| '+link('Evidence' if k=='evidence50' else k.title(),p/'Review.md')+' | '+' | '.join(proof)+' |')
    for col in ('agent','task','sha256','normalized','file'):
        need(len({r[col].casefold()for r in rows})==len(rows)==33,'overlap '+col)
    paths=[BASE/r['file']for r in rows]
    need(not any(f.samefile(g)for i,f in enumerate(paths) for g in paths[i+1:]),'identical paths')
    report+=['','Each specialist has one output and each critic has a separate check. The [review record](Verification.json) also distinguishes the same cash gap calculated in two different ways. Do not add those explanations together.','']
    result=dict(teams=pins,owners=rows,previous_inactive=sum(map(len,owners.values()))-len(rows),pairs=33*32//2,
                independent_reconciliations=ledger(),fresh_sales=0,roster_sha256=sha(H/'Roster.json'))
    return {'Team.md':'\n'.join(report),'Verification.json':json.dumps(result,sort_keys=True,indent=2,ensure_ascii=False)+'\n'},pins
def check():
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__,'Use Python 3.12 -B -I -S')
    need(sys.argv[1:] in ([],['seal'],['--teams']),'Unknown option')
    content,pins=inspect()
    if sys.argv[1:] in (['seal'],['--teams']):
        for name,snap in pins.items():
            command='relay33/'+name+'/verify.py'
            need(sha(LAB/command)==snap['verify.py'],'changed verifier')
            p=subprocess.run([sys.executable,'-B','-I','-S',command],cwd=LAB,capture_output=True,timeout=160)
            need(not p.returncode,name+' '+(p.stderr+p.stdout)[-520:].decode('utf8','replace'))
            print(name,'passed',flush=True)
        need((content,pins)==inspect(),'changed during run')
    if sys.argv[1:]==['seal']:
        need(all(not(H/name).exists()for name in content),'prior seal')
        for name,s in content.items():
            with (H/name).open('xb') as out:out.write(s.encode('utf8'))
    for name,s in content.items():need((H/name).read_bytes()==s.encode('utf8'),name)
    print('33 returned, 95 inactive, 528 pairs checked. Four cash gaps matched by two independent reconciliations each. Zero fresh paper sales.')
if __name__=='__main__':check()
