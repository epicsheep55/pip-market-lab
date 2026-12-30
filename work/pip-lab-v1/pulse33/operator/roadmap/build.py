"""Refresh the existing local roadmap with verified research counts. No account client runs."""
from pathlib import Path
from hashlib import sha256
from html import escape as esc
from html.parser import HTMLParser
from decimal import Decimal as D
import json,runpy,sys,re,os,tempfile

HERE=Path(__file__).resolve().parent
OP=HERE.parent
PULSE=OP.parent
ROOT=OP.parents[3]
OUT=ROOT/'outputs'/'Pip-Strategies'/'Roadmap.html'
ORIGINAL='92ee818dc74727be8464cff665deb439947dc8126ef0d1ee23acb02262117b0e'
PREVIOUS=HERE/'Previous.html.txt'
OLD='const model='
READOUT='<div class="readout" aria-label="30 December price study">'
LINK='../../work/pip-lab-v1/pulse33/'
def need(valid,why):
    if not valid:raise ValueError(why)
def digest(b):return sha256(b).hexdigest()
def load(path):return json.loads(path.read_bytes())
def encode(x):return (json.dumps(x,sort_keys=True,ensure_ascii=True,indent=2,allow_nan=False)+'\n').encode('ascii')
def base():
    data=PREVIOUS.read_bytes()
    need(digest(data)==ORIGINAL,'Roadmap baseline changed')
    return data.decode('utf8')
def model(s):
    need(s.count(OLD)==1,'Missing study')
    i=s.index(OLD)+len(OLD)
    obj,n=json.JSONDecoder().raw_decode(s[i:])
    need(s[i+n:].startswith(';\nconst get='),'Unexpected script')
    return obj,i,i+n
def assert_gates(m):
    need([(x.get('gone'),x.get('n'))for x in m['steps']]==[(1,4),(0,1),(0,1),(0,100),(0,4),(None,None)],'Recheck criteria')
    need(len(m['links'])==45 and [m['steps'][0]['todo'][0][0],m['steps'][5]['near']]==['done','Your decision'],'Recheck decisions')

def evidence():
    forward=OP/'paper/forward'
    ns=runpy.run_path(str(forward/'proof.py'))
    obs=ns['S']['packets']()
    proof=ns['verify'](obs)
    score=ns['S']['run']()
    known=score['received']
    need(proof['observed_slots']==known and score['orders']==proof['orders']==0 and score['cash_baseline_usd']=='8.00','Incomplete proof')
    current=max(obs[k]['seen'] for k in known)
    opening=sum(x['seen_open']is not None for x in score['pairs'])
    complete=sum(x['interval_valid']for x in score['pairs'])
    news=score['matched_news_pairs']
    fixed=score['groups']['fixed']
    cost=next(r for r in fixed['costs']if r['per_side_bps']==5)
    pending=sum(r['group']=='fixed' and r['status']=='unpriced exit' and r['period']+'2' not in score['sources']
                and current<ns['R']['stamp'](ns['R']['SLOTS'][r['period']+'2']+120*ns['R']['SEC']) for r in score['rows'])
    released=load(OP/'Published.json')
    need(released['jobs']==10 and released['orders']==0 and released['job_receipt']==digest((OP/'Ten.json').read_bytes())
         and load(OP/'TenCheck.json')==load(PULSE/'evidence50/ten/TenProof.json'),'Parallel evidence')
    previous=load(OP/'paper/continuity/Result.json')
    need(previous['tickers']['passed_records']==25 and len(previous['issuer_proxy']['ever_passed'])==5,'Price sequence')
    old=load(OP/'paper/history/Result.json')
    need(old['totals']['pair']==20 and old['orders']==0,'Historical proof')
    connection=load(HERE/'Clock.json')
    need(connection['method']=='get_clock' and connection['orders']==0 and connection['is_open']is True,'Market sign-in')
    need(load(OP/'paper/FinalRead.json')['observed']['received']==21,'Market access')
    eligible=load(OP/'paper/Eligibility.json')
    need(eligible['orders']==0 and eligible['total_cost_ceiling_usd']=='0.80'and not eligible['execution_allowed']and
         eligible['fractional_minimum_usd']=='1.00','Affordability')
    need(len(known)<=6 and 0<=news<=complete<=opening<=3 and 0<=cost['n']<=12,'Coverage')
    return {'research_only':True,'orders':0,'clock':current,'gates':[[1,4],[0,1],[0,1],[0,100],[0,4],None],
            'stock_reads':len(known),'complete_intervals':complete,'news_pairs':news,'news_openings':opening,
            'tagged_openings':sum(d['news']is not None for d in proof['selection_checks']),
            'reference_priced':cost['n'],'positive_at_5bps':cost['positive'],'net_if_priced':cost['net_of_priced'],
            'pending':pending,'open_examples':fixed['counts'].get('unpriced exit',0)-pending,'no_entry':fixed['counts'].get('entry held',0),
            'sha256_by_slot':score['sources'],'jobs_matched':released['jobs'],'history_priced':old['totals']['pair'],
            'issuer_count':len(previous['issuer_proxy']['ever_passed']),'orders_eligible':0,'source_roadmap':ORIGINAL,
            'income':digest((HERE/'Income.json').read_bytes())}

def bar(name,t,n,us=True):
    need(type(t)is int and type(n)is int and 0<=t<=n and n>0,'Bad measure')
    pct=100*t/n
    attr='pu-us'if us else 'pu-core'
    return f'<div class="pu-track {attr}" role="progressbar" aria-label="{esc(name)}" aria-valuemin="0" aria-valuemax="{n}" aria-valuenow="{t}" aria-valuetext="{t} of {n}"><span style="width:{pct:.6f}%"></span></div>'
def card(kind,name,t,n,small,us):
    color='pu-us'if us else 'pu-core'
    pct=round(100*t/n)
    return f'<div class="pu-card"><span class="pu-kicker {color}">{kind}</span><h2 class="pu-name">{name}</h2><div class="pu-val"><b>{pct}%</b><span>{t} / {n}</span></div>{bar(name,t,n,us)}<p class="pu-desc">{small}</p></div>'
def row(name,t,n,note):
    return f'<div class="pu-line"><b>{name}</b><span class="pu-num">{t} / {n}</span>{bar(name,t,n)}<p class="pu-desc">{note}</p></div>'
def strip(e,full):
    a,b,n=e['stock_reads'],e['complete_intervals'],e['reference_priced']
    clocks=e['clock'][11:16]+' UTC'
    badge=f'{e["positive_at_5bps"]} of {n} priced examples gained' if n else 'No priced results yet'
    items=[
       card('$8 goal · Step 1','Market checks',1,4,'A 50¢ buy and resale still need verified prices.',False),
       card('$8 goal · Step 4','Verified paper sales',0,100,'Only fresh trades under one qualifying rule count.',False),
       card('US stocks · Research','Alpaca readings',a,6,'The 20:32 UTC opening was missed.' if full and 'c1' not in e['sha256_by_slot'] else 'Three opening checks and three later checks planned.',True),
       card('US stocks · Research','Timed intervals',b,3,'Both readings must arrive inside their windows.',True)]
    lines=[
       row('Paper connections',2,2,'The paper app and the trading API each returned market data.'),
       row('Parallel tests',e['jobs_matched'],10,'All ten matched their saved results. Each model uses its own assumptions.'),
       row('Earlier Apple samples',e['history_priced'],20,'Twenty earlier sessions had usable prices. At 0.05% each way, five gained.'),
       row('New stock examples',n,12,'Four preset stocks in each of three intervals. Each $1 example exceeds the 80¢ limit.'),
       row('News comparisons',e['news_pairs'],3,'Each needs a fresh article and a different company without a recent mention. Both need buy and sell prices.')]
    pnl=''
    if n:
        amt=D(e['net_if_priced'])*100
        verb='lost'if amt<0 else 'gained'if amt>0 else 'changed by'
        pnl=f'The {n} priced $1 examples {verb} <b>{abs(amt):.3f}¢ combined</b> with a modeled 0.05% charge each way. '
    if e['pending']:pnl+=str(e['pending'])+' more await the scheduled second price. '
    if e['open_examples']:pnl+=str(e['open_examples'])+' had no usable sale quote. '
    if e['no_entry']:pnl+=str(e['no_entry'])+' had no usable opening price. '
    if full and 'c1'not in e['sha256_by_slot']:pnl+='The missing 20:32 opening left four examples without an entry. '
    if n!=12:pnl+=('The full result remains unknown. ' if full else 'The full set has no total yet. ')
    if e['tagged_openings']==0:pnl+=f'No separate news pair qualified in {e["news_openings"]} opening checks. '
    links=[('../Pip-Pulse/Pulse.html#prices','Alpaca prices'),(LINK+'operator/paper/Review.md','Workflow review'),
           (LINK+'operator/paper/continuity/Review.md','Five price checks'),(LINK+'operator/paper/forward/Plan.md','Comparison rules')]
    if full:links.insert(0,('../Pip-Pulse/Review.html','Stock results'))
    links=''.join(f'<a href="{esc(u)}">{title} ↗</a>'for u,title in links)
    return f'''<div id="verified-progress" class="pip-update" aria-label="Verified progress" role="region">
<div class="pu-grid">{''.join(items)}</div>
<p class="pu-fine">30 Dec 2026 · {clocks} · Progress counts completed checks. The stock study is separate from the $8 goal. No orders were sent.</p>
<details class="pu-details" id="stock-progress"><summary>Stock research &nbsp; <span class="pu-badge">{badge}</span></summary><div class="pu-body">
{''.join(lines)}
<p class="pu-note"><b>The $8 stock model held cash.</b> Its 10% limit allows 80¢. An eligible fractional purchase requires at least $1 before costs. {pnl}</p>
<div class="pu-links">{links}</div>
</div></details></div>'''
def edition(folder):
    result=evidence()
    if folder.startswith(('final4','dec31')):
        result['later']=runpy.run_path(str(OP/'later/section.py'))['evidence']()
    if folder.startswith('dec31'):
        result['progress31']=runpy.run_path(str(OP/'progress31/progress.py'))['evidence'](folder)
    return result

def make(e,full):
    src=base()
    obj,lo,hi=model(src)
    assert_gates(obj)
    original=obj['lead']
    name='Step 1 of 6. Pip still needs one approved market with fresh buy and sell prices. The $8 strategy has yet to prove repeatable gains after costs.'
    obj['lead']=name
    obj['asof']='Research only · 30 Dec 2026'
    need(src.count(READOUT)==src.count('</style>')==1,'Missing target')
    dump=json.dumps(obj,ensure_ascii=True,allow_nan=False).replace('<',r'\u003c')
    s=src[:lo]+dump+src[hi:]
    s=s.replace('<p id="lead"></p>',f'<p id="lead">{name}</p>')
    stats=''
    if 'income'in e:
        bench=runpy.run_path(str(HERE/'income.py'))
        need(e['income']==digest((HERE/'Income.json').read_bytes())and bench['cases']()==load(HERE/'Income.json'),'Income model changed')
        stats=bench['panel'](row,LINK)
        need(stats.count('role="progressbar"')==3,'Income controls')
    s=s.replace(READOUT,strip(e,full)+stats+'\n'+READOUT)
    s=s.replace('<b>30 Dec</b> · 5 entry checks · 0 price pairs','<b>Earlier crypto study</b> · 5 entry checks · 0 price pairs')
    s=s.replace('</style>',(HERE/'update.css').read_text('utf8')+'\n</style>')
    out,_,_=model(s)
    need(out==obj and original!=name and s.count('class="pu-card"')==4,'Incorrect model')
    need(s.count('role="progressbar"')==(12 if stats else 9) and s.count('<script')==src.count('<script')==1,'Incorrect controls')
    if 'later' in e:
        need(full and bool(stats),'Missing earlier results')
        render=runpy.run_path(str(OP/'later/section.py'))['render']
        s=render(s,e['later'],row,LINK)
        need(s.count('role="progressbar"')==15 and s.count('<script')==1,'Unexpected stock controls')
    if 'progress31' in e:
        progress=runpy.run_path(str(OP/'progress31/progress.py'))
        s,lead=progress['render'](s,e,card,row,LINK)
        m,b,f=model(s)
        m['asof']='Research only · '+progress['local'](e['progress31']['asof']).strftime('%d %b %Y')
        m['lead']=lead
        changed=json.dumps(m,ensure_ascii=True,allow_nan=False).replace('<',r'\u003c')
        s=(s[:b]+changed+s[f:]).replace('<p id="lead">'+name+'</p>','<p id="lead">'+esc(lead)+'</p>')
        need(model(s)[0]==m and s.count('<script')==1,'Invalid progress refresh')
    return s.encode('utf8')
class Check(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs=[]
        self.ids=set()
    def handle_starttag(self,tag,attrs):
        x=dict(attrs)
        if 'id'in x:
            need(x['id']not in self.ids,'Duplicate identifier')
            self.ids.add(x['id'])
        if tag=='a' and 'href'in x:self.refs.append(x['href'])
def validate(raw):
    doc=raw.decode('utf8')
    m,b,f=model(doc)
    src=base()
    old,start,end=model(src)
    assert_gates(m)
    need({k:v for k,v in old.items()if k not in ('lead','asof')}=={k:v for k,v in m.items()if k not in ('lead','asof')},'Study overwritten')
    need(src[end:]==doc[f:] and src[src.index('<script>'):start]==doc[doc.index('<script>'):b],'Script changed')
    audit=Check()
    audit.feed(doc)
    prior=Check()
    prior.feed(src)
    need(prior.ids<=audit.ids and set(prior.refs)<=set(audit.refs),'Previous content missing')
    from urllib.parse import urlsplit,unquote
    paths=set()
    for url in [*audit.refs,*m['links'].values()]:
        part=urlsplit(url)
        need(not part.netloc and not part.scheme and not part.path.startswith(('/','\\')),'Nonlocal link')
        file=(OUT.parent/unquote(part.path)).resolve()
        need(file.is_relative_to(ROOT)and file.is_file(),'Missing local link '+part.path)
        paths.add(file)
    return {'links':len(paths),'ids':len(audit.ids),'unchanged_links':len(set(old['links'].values())),'gates_unchanged':True}

def fresh(path,data):
    with path.open('xb')as stream:stream.write(data)
def stage(folder,full=False):
    e=edition(folder)
    if full:
        dest=OP/'paper/forward'
        need((dest/'Result.json').is_file()and (dest/'Review.html').read_bytes()==(ROOT/'outputs/Pip-Pulse/Review.html').read_bytes(),'Missing final study')
        need(load(dest/'Result.json')['sources']==e['sha256_by_slot'],'Changed input selection')
    raw=make(e,full)
    status=validate(raw)
    dest=HERE/folder
    dest.mkdir()
    fresh(dest/'Evidence.json',encode(e))
    fresh(dest/'Roadmap.html',raw)
    proof={'sha256':digest(raw),'base':digest(OUT.read_bytes()),'full':full,**status}
    fresh(dest/'Ready.json',encode(proof))
    print(json.dumps(proof))
def publish(folder,approved):
    dest=HERE/folder
    ready=load(dest/'Ready.json')
    raw=(dest/'Roadmap.html').read_bytes()
    need(ready['sha256']==approved==digest(raw) and ready['base']==digest(OUT.read_bytes()),'Candidate or original changed')
    e=edition(folder)
    proved={load(p)['sha256'] for p in HERE.glob('*/Published.json')
            if (p.parent/'Roadmap.html').is_file()and digest((p.parent/'Roadmap.html').read_bytes())==load(p)['sha256']}
    need(ready['base']==ORIGINAL or ready['base'] in proved,'Prior release changed')
    need(raw==make(e,ready['full']) and e==load(dest/'Evidence.json'),'Evidence has advanced')
    checked=validate(raw)
    need(OUT.is_file()and not OUT.is_symlink() and OUT.resolve()==OUT and (OUT.parent/'Dashboard.html').is_file(),'Target changed')
    fd,tmp=tempfile.mkstemp(prefix='pip-study-',suffix='.html.tmp',dir=OUT.parent)
    try:
        with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
        need(digest(OUT.read_bytes())==ready['base'],'Concurrent edit')
        os.replace(tmp,OUT)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    need(OUT.read_bytes()==raw,'Publication mismatch')
    fresh(dest/'Published.json',encode({**ready,**checked,'previous_preserved':True}))
    print('Updated Roadmap.html',approved)
if __name__=='__main__':
    need(sys.version_info[:2]==(3,12)and __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'Use Python 3.12 -B -I -S')
    a=sys.argv[1:]
    need(len(a)in (2,3)and re.fullmatch('[a-z][a-z0-9]{1,15}',a[1]),'Choose stage or publish and a candidate label')
    if a[0]=='stage'and len(a)==2:stage(a[1],a[1].startswith(('final','dec31')))
    elif a[0]=='publish'and len(a)==3:publish(a[1],a[2])
    else:raise SystemExit('Explicit action required')
