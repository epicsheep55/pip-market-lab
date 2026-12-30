"""Describe frozen public quote coverage and upper bounds at the intended size."""
from pathlib import Path
import json,hashlib,sys
LAB=Path(__file__).resolve().parent.parent
HERE=Path(__file__).resolve().parent
def need(test,s='count'):
    if not test:raise ValueError(s)
def sha(b):return hashlib.sha256(b).hexdigest()
def put(name,b):
    p=HERE/name
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(p.read_bytes()==b,'changed')
def main(n,head,side):
    need(n in (5,10),'cutoff')
    refs={}
    def read(name):
        b=(LAB/name).read_bytes()
        refs[name]=sha(b)
        return json.loads(b)
    an=f'screen_size/Review-{n}.json'
    bn=f'first_cost/Summary-{n}.json'
    checka=f'screen_size/Audited-summary-{n}.json'
    checkb=f'first_cost/Review-whole{n}.json'
    a=read(an);b=read(bn);c=read(checka);d=read(checkb)
    need(head==refs[an]==b['parent']==c['source'] and side==refs[bn]==d['checked'],'inputs')
    need(d['parent_ids']==a['ids'] and d['inputs']==b['ids'] and c['method']==a['pin'] and d['study']==b['pin'],'parents')
    need(a['available']==b['available']==d['verified_blocks']==n,'incomplete periods require separate accounting')
    for obj,lab,verifier in [(c,'sizing_referee','verify.py'),(d,'first_cost_replica','replica.py')]:
        need(sha((LAB/'teams'/lab/verifier).read_bytes())==obj['validator'],'independent method '+lab)
    stats=a['summary']['scan'];groups=a['summary']['groups'];counts=b['counts']
    for k,v in stats.items():
        if k!='exclusions':need(v==c['counts'][k],k)
    def count(name):return sum(pool['n']for pool in counts[name].values())
    need(count('all_approvals')==stats['approvals'])
    for name,g in groups.items():
        need(g['anchors']==count(name)==c['counts']['groups'][name]['anchors'])
        need(g['recorded'].get('bound',0)==c['counts']['groups'][name]['bound'])
    name='approved'
    def band(k):
        m=groups[k]
        return m['anchors'],m['recorded'].get('bound',0)
    first,usable=band(name)
    all_n=count('all_approvals')
    def categories(group,profile):
        g=groups[group]
        items=g['profiles'][profile]['fixed']
        bound=g['recorded'].get('bound',0)
        lost=items.get('no_target',0)
        changed=sum(v for k,v in items.items()if k.startswith('changed_'))
        matched=sum(v for k,v in items.items()if k.startswith('same_'))
        pass_count=items.get('same_ok_yes_yes',0)
        need(matched+changed+lost==bound)
        return bound,changed,items.get('changed_stop',0),matched,pass_count,lost
    def possible(group,sol,width,created,tracker,currency):
        t=b['projections'][group][currency][f's{sol}_w{width}_n{created}_t{tracker}']
        need(sum(t.values())==counts[group][currency]['n'])
        return [t[k]for k in ('impossible','smaller','room','unknown')]
    lines=[]
    def append(x=''):lines.append(x)
    def add(*items):append('| '+' | '.join(str(v)for v in items)+' |')
    def table(*items):add(*items);add(*['---'for v in items])
    for category in counts:
        for label,record in counts[category].items():
            need(sum(record['recorded'].values())==record['n'])
        for coin in ('wrapped','usdc'):
            for price in (45,60,75):
                for width in (165,170):
                    for create in (0,1,2):
                        for track in (0,90,160):
                            possible(category,price,width,create,track,coin)
    names={'approved':'First approval','first':'First review','quoted':'First usable quote','risk':'First 7+ with both risks','all_approvals':'Approvals including repeats'}
    profile='170_both'
    _,changed,failed,same,passed,other=categories(name,profile)
    append('# Would the stored price cover the actual purchase size?')
    append()
    append(f"**{same} of {first} first approvals had a usable price at the same amount in the two-deposit example.** Of {usable} quotes with a usable conversion rate, {changed} changed size. {passed} stayed at the same size and met the theoretical mark and both recorded resale thresholds. These are recorded observations. They cannot prove a fill, a refusal by the wallet or how much was earned.")
    append()
    append(f"28 December 2026 UTC · 02:00–{2+2*n:02d}:00 · {n} two-hour periods · {stats['rows']:,} reviews · {stats['pools']:,} pool-periods · {all_n} approvals including repeats. The largest observed within-period gap rounded up to {stats['gap_ceiling']} seconds. A pool can occur in more than one period. The groups below overlap.")
    append()
    append('## Which market did each review concern?')
    append()
    table('Coverage group','All','Wrapped SOL','USDC','Other PumpSwap','Other or unknown venue','42¢','62¢','82¢','Other plan')
    for k in names:
        q=counts[k]
        plans=[sum(t['plans'].get('p'+str(n),0)for t in q.values())for n in (420000,620000,820000)]
        add(names[k],count(k),*[q[v]['n'] for v in ('wrapped','usdc','other','elsewhere')],*plans,count(k)-sum(plans))
    append()
    append('Pool labels describe the quoted market. They tell us nothing about which token accounts the wallet already owns. Each first observation is per pool and period. The risk group may include rejected votes. A refused price or altered amount is not a trading loss.')
    append()
    append('## Did the amount stay the same at the recorded rate?')
    append()
    table('Group','New accounts','Bound prices','Amount changed','Of those, stop impossible','Same amount','Of those, passed thresholds','No usable plan')
    for group in groups:
        for label,cat in [('Both','both'),('Destination','target'),('Neither','none')]:
            add(names[group],label,*categories(group,'170_'+cat))
    append()
    append('The main example uses $60 per SOL, a 170-byte destination and a 165-byte bridge. A change invalidates the saved resale comparison for the new quantity. Passing requires an unchanged amount, room for the opening mark, at least 95% recovery and the strict stop on recorded proceeds. The final independent valuation is unknown.')
    append()
    append('## Could even a perfect price leave room?')
    append()
    append('The favorable calculation below is a different question. It assumes parity, a 42¢ floor, an 82¢ budget including the initial charge, a full deposit with no refund, and no extra pool charge. It allows a smaller principal only when that might pass both the spending limit and an immediate stop. The scanner would need a new price for any new size. All examples use a 170-byte destination. The tracker sensitivity adds a hypothetical 90-byte account.')
    append()
    table('Group','Currency','SOL','New','Extra tracker','Impossible','Only smaller','Room at plan','Unknown')
    for group in ('approved','all_approvals'):
        for currency in ('wrapped','usdc'):
            if counts[group][currency]['n']==0:continue
            for price,created,track in [(60,0,0),(60,1,0),(60,2,0),(60,2,90),(45,2,0),(75,2,0)]:
                add(names[group],currency,'$'+str(price),created,'Yes'if track else 'No',*possible(group,price,170,created,track,currency))
    append()
    append('For direct USDC, two new accounts are only a stress case. The full grid also varies destination width and a 160-byte tracker. None of this identifies which charges occurred. The same approvals are repeated across assumptions.')
    append()
    append(f'[Sizing plan](../screen_size/Plan.md) · [Sizing counts](../{an}) · [Sizing check](../{checka}) · [Purchase cost plan](../first_cost/Plan.md) · [All projections](../{bn}) · [Cost check](../{checkb})')
    out=('\n'.join(lines)+'\n').encode()
    fn='Earlier.md'if n==5 else 'README.md'
    put(fn,out)
    doc={'periods':n,'inputs':refs,'report':sha(out),'program':sha(Path(__file__).read_bytes()),'rows':stats['rows'],'first':first,'approvals':all_n,'same':same,'passed':passed}
    put(f'Receipt-{n}.json',(json.dumps(doc,indent=2,sort_keys=True)+'\n').encode())
    print(fn,sha(out),stats['rows'],first,all_n,same,passed)
if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main(int(sys.argv[1]),*sys.argv[2:])
