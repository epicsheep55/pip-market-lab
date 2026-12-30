"""Aggregate the public fields of PIP-91. No orders, private history or extra requests."""
import sys,time,re
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'quote_gaps'))
import report as gap
base,day,lot,lib,check=gap.base,gap.day,gap.lot,gap.lib,gap.check
DESIGN='2423ac4d69a7406e7dd991db7afeb9d8fec83e03ee1fe346a446b4d9f3c849ef'
LIMITED={'429','cooldown','local_limit'}
FIELDS=set('identity no_count zero invalid_count time_missing future inconsistent stale looks_current'.split())
PRIMARY=LIMITED|set('unavailable no_fresh sparse sample malformed unknown'.split())
BACKUP=(PRIMARY-LIMITED-{'unavailable'})|{'not_reported'}
PREFIX='GeckoTerminal: '
END=' (WSOL converted at observed SOL/USD)'
DETAIL=re.compile(r'([0-9]{1,5}) swaps in 5m sample, ([0-9]{1,5}) signers, ([0-9]{1,5}) repeat swaps, ([0-9]{1,5}) tracked signers(?:, ([0-9]{1,5}) earlier fills from overlapping samples)?')
def method():
    gap.guard(DESIGN)
    app=day.gate.APP
    pins={'data/evidence.py':'3bcaf8eabb82ac15178cbd616a6b300d02aee6adf16ed8da49e578bc3903f40b',
          'data/shrine.py':'5388dc42c8b558d6b858de00aced0dae0ba07a322029a0e6b4a5ef39548569bd',
          'data/gecko_window.py':'86bfae8b02e56c2a64db14774d22202a8d0c5f168e285e620d0ac8f60871cab0',
          'data/flow_continuity.py':'ea25932f0b4a368992a54d3e434f323653740ff0934ebf16644662d5e59d9163',
          'agents/common.py':'5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1'}
    for k,pin in pins.items():check(day.sha(day.gate.read(app/k))==pin)
    return dict(parent=DESIGN,extra=pins,files={f:day.sha(day.blob(HERE/f))for f in ['Plan.md','observe.py','test.py']})
def guard(pin):
    z=day.confirmed(HERE/'Design.json',pin)
    check(z['method']==method()and type(z['at'])is int and z['at']<lib.PERIODS[2][0])
def save(file,obj):
    p=HERE/file
    check(p.resolve()==p and p.parent==HERE)
    packet=day.reader.enc(obj)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(packet)
    check(day.blob(p)==packet)
    return day.sha(packet)
def field(e,at):
    if not all(e.get(k)for k in ('mint','pair','creator')):return 'identity'
    n=e.get('seller_wallets')
    if n is None:return 'no_count'
    if type(n)is not int or not 0<=n<=10**9:return 'invalid_count'
    if n==0:return 'zero'
    f,s=e.get('flow_at'),e.get('sale_at')
    if not all(type(q)in(int,float)and 0<=q<=1e20 for q in [at,s,f]):return 'time_missing'
    if max(s,f)>at:return 'future'
    if s>f:return 'inconsistent'
    if at-s>120 or at-f>120:return 'stale'
    return 'looks_current'
def detail(text,backup=False):
    if backup and text in ('oversized tape','malformed tape','conflicting trade identity across overlapping samples','too many distinct swaps in sample'):return 'unknown'
    if text=='no fresh swaps':return 'no_fresh'
    if text in ('malformed tape','oversized tape','invalid or unsupported trade amount',
                'too many distinct swaps in sample','conflicting trade identity across overlapping samples'):
        return 'malformed'
    m=DETAIL.fullmatch(text)
    if m:
        t,w,r,k,b=map(int,m.groups('0'))
        allowed=(m[5]is None and 0<t<=300)or(not backup and 1<=b<=600 and t==b+300)
        if allowed and 0<w<=t and t-w==r and k<=w:
            return 'sparse'if t<5 else'sample'
    return 'unknown'
def note(notes):
    absent='unknown','not_reported'
    if type(notes)not in (tuple,list):return absent
    a=[s for s in notes if type(s)is str and s.startswith(PREFIX)]
    if len(a)!=1 or len(a[0])>512:return absent
    t=a[0][len(PREFIX):]
    primary,mark,extra=t.partition(' / Shrine: ')
    if primary=='HTTP 429':p='429'
    elif primary=='HTTP 429 cooldown':p='cooldown'
    elif primary=='local request limit':p='local_limit'
    elif primary=='HTTP 200':p='unknown'
    elif primary in ('timeout','unavailable')or re.fullmatch(r'HTTP [1-5][0-9]{2}',primary):p='unavailable'
    else:p=detail(primary)
    if not mark:return p,'not_reported'
    if (' / Shrine: 'in extra or not extra.endswith(END)or
            not (p in LIMITED or primary=='unavailable' or re.fullmatch(r'HTTP 5[0-9]{2}',primary))):
        return absent
    b=detail(extra[:-len(END)],True)
    if b=='unknown'and extra[:-len(END)]!='stale or invalid pool quote':return absent
    return p,b
def checked_note(notes,venue,denomination):
    p,b=note(notes)
    if b!='not_reported'and (venue!='pumpswap'or denomination!='wrapped'):
        return 'unknown','not_reported'
    return p,b
def count(visits):
    a=[q['diagnosis'] for q in visits if q['quote_state']=='skipped_sale']
    return dict(n=len(visits),skipped=len(a),limited=sum(p in LIMITED for f,p,b in a),
        backup_seen=sum(b!='not_reported'for f,p,b in a),
        limited_backup=sum(p in LIMITED and b!='not_reported'for f,p,b in a),
        limited_no_sellers=sum(p in LIMITED and f in ('no_count','zero')for f,p,b in a),
        fields=dict(Counter(f for f,p,b in a)),primary=dict(Counter(p for f,p,b in a)),
        backup=dict(Counter(b for f,p,b in a)))
def margins(x):
    h=x['limited'];b=x['backup_seen'];t=x['skipped']
    n=x['fields'].get('no_count',0)+x['fields'].get('zero',0)
    out=[t,x['n']-t,x['primary'].get('unavailable',0)-(b-x['limited_backup'])]
    for r,k in [(b,'limited_backup'),(n,'limited_no_sellers')]:
        joint=x[k]
        out.extend((joint,h-joint,r-joint,t-h-r+joint))
    return out
def validate(rows):
    day.fixed_only(rows)
    check(len(rows)==8 and lib.merge([rows[c]for c in ('direct','wrapped','other')])==rows['all'])
    check(rows['direct']['backup_seen']==0 and rows['other']['backup_seen']==0)
    for group,t in rows.items():
        a=t['skipped']
        check(a<=t['n'] and sum(t['fields'].values())==sum(t['primary'].values())==sum(t['backup'].values())==a)
        for k,allowed in [('fields',FIELDS),('primary',PRIMARY),('backup',BACKUP)]:check(set(t[k])<=allowed)
        h=t['limited'];b=t['backup_seen']
        check(h==sum(t['primary'].get(k,0)for k in LIMITED) and b==a-t['backup'].get('not_reported',0))
        for left,right,match in [(h,b,t['limited_backup']),
                  (h,t['fields'].get('zero',0)+t['fields'].get('no_count',0),t['limited_no_sellers'])]:
            check(max(0,left+right-a)<=match<=min(left,right))
        check(b-t['limited_backup']<=t['primary'].get('unavailable',0))
    merged=lib.merge([rows['quarter_all'],rows['late_all']])
    check(merged['n']<=rows['all']['n']and merged['skipped']<=rows['all']['skipped'])
    for key in ('quarter','late'):
        prev=rows[key+'_first'];full=rows[key+'_all']
        for x,y in [(prev,full),(full,rows['all']),(merged,rows['all'])]:
            check(all(0<=p<=q for p,q in zip(margins(x),margins(y),strict=True)))
            for k,item in x.items():
                if isinstance(item,int):check(item<=y[k])
                else:check(all(v<=y[k].get(m,0)for m,v in item.items()))
def assemble(reader,visits,a,qr):
    flat=[z for rows in visits.values()for z in rows]
    def division(q):
        if q['pool'][3]=='pumpswap'and q['denomination']in ('direct','wrapped'):return q['denomination']
        return 'other'
    groups={'all':count(flat)}
    for k in ('direct','wrapped','other'):groups[k]=count([v for v in flat if division(v)==k])
    for k,(lo,hi)in gap.DELAYS.items():
        first=[];every=[]
        for rows in visits.values():
            anchor=lot.choices(reader,rows,'approved',a)
            if anchor is None:continue
            sub=[x for x in rows if lo<=gap.D(str(x['at']))-gap.D(str(anchor['at']))<=hi]
            every.extend(sub)
            if lot.compare(rows,anchor,lo,hi)['outcome']=='later_quote':
                check(sub)
                first.append(sub[0])
        p=qr['approved'][k]
        check(len(every)==sum(p['visits'].values())and dict(Counter(z['quote_state']for z in first))==p['missing'])
        groups[k+'_first']=count(first)
        groups[k+'_all']=count(every)
    validate(groups)
    return groups

def parents(i,pair,gaps):
    c=gap.linked(i,pair)
    z=day.confirmed(gap.HERE/f'Gap-{i}.json',gaps)
    check(z['source']==pair and z['pin']==DESIGN and z['index']==i)
    return c,z['groups']
def summarize(rows):
    if not rows:return
    for k in ('all','quarter_first','late_first'):
        x=rows[k]
        print(k,x['n'],x['skipped'],x['limited'],x['backup_seen'],x['fields'],x['primary'])
def read(i,pin,pair,gaps):
    check(0<=i<10 and not(HERE/f'Sale-{i}.json').exists())
    guard(pin)
    prev,qr=parents(i,pair,gaps)
    a,b=lib.PERIODS[i];reader=day.gate.visits()
    parse=reader.parse;labels=base.constants()
    def parse_extra(v):
        q=base.prices.decorate(v,lambda x:lot.item(parse,x),labels)
        e=v['evidence']
        q['quote_state']=day.gate.quote_state(e)
        if q['quote_state']=='skipped_sale':
            q['diagnosis']=(field(e,v['at']),*checked_note(e.get('notes'),q['pool'][3],q['denomination']))
        return q
    reader.parse=parse_extra
    rows,bad=reader.source(a,b)
    check(day.reader.enc(lib.compare(reader,rows,bad.copy(),a,b))==day.reader.enc(prev),'quantity period disagrees')
    visits,_=lot.prepare(reader,rows,bad,a,b)
    table={k:{t:gap.count(reader,visits,k,a,*limits) for t,limits in gap.DELAYS.items()}for k in lib.GROUPS}
    check(day.reader.enc(table)==day.reader.enc(qr),'gap period disagrees')
    groups=assemble(reader,visits,a,qr)
    check(groups['all']['n']==prev['scan']['rows'] and groups['all']['skipped']<=prev['scan']['grades'].get('no_full_quote',0))
    guard(pin);check(parents(i,pair,gaps)==(prev,qr))
    doc=dict(pin=pin,index=i,pair=pair,gap=gaps,groups=groups)
    print('sale',i,save(f'Sale-{i}.json',doc))
    summarize(groups)
def total(n,pin,ids):
    check(n in (5,10)and len(ids)==n and time.time()>=lib.PERIODS[n-1][1]+30)
    guard(pin)
    missing=[];early=[];fresh=[]
    for i,k in enumerate(ids):
        f=HERE/f'Sale-{i}.json'
        if k=='missing':
            check(not f.exists());missing.append(i)
            continue
        d=day.confirmed(f,k)
        check(d['pin']==pin and d['index']==i)
        prev,qr=parents(i,d['pair'],d['gap'])
        validate(d['groups'])
        (early if i<2 else fresh).append(d['groups'])
    def combine(rows):
        if not rows:return None
        u=lib.merge(rows)
        validate(u)
        return u
    doc=dict(n=n,pin=pin,inputs=ids,missing=missing,early=combine(early),fresh=combine(fresh))
    print('total',n,save(f'Total-{n}.json',doc))
    summarize(doc['fresh'])
if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12))
    argv=sys.argv[1:]
    if argv==['seal']:
        t=int(time.time());check(t<lib.PERIODS[2][0])
        print('seal',save('Design.json',dict(at=t,method=method())))
    elif argv[0]=='take' and len(argv)==5:read(int(argv[1]),*argv[2:])
    elif argv[0]=='total':total(int(argv[1]),argv[2],argv[3:])
    else:raise ValueError('arguments')
