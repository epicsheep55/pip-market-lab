"""Offline illustration of verified repeat outcomes."""
from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,zipfile,sys,io,csv,base64
import repeats as r
import repeat_math as m
from verify_repeat import arbitration,get
HERE=r.HERE
DESK=HERE.parent/'desk'
PUBLIC=HERE.parents[3]/'outputs/Pip-Leap/Repeats'
FONTS=HERE.parents[2]/'pip-marks/dashboard/web'
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(p):
    m.check(p==p.resolve())
    return p.read_bytes()
def data(n):
    m.check(type(n)is int and 9<=n<=60 and r.time.time()>r.c.at(n-1)+1100)
    m.check(sha(safe(HERE/'check-lock.json'))=='bf00c71d4689e593109112763c64406ccbc32c57ff544ee3f394a43f72ceff88')
    locks=r.c.uns(safe(HERE/'check-lock.json'))
    m.check(sha(safe(HERE/'verify_repeat.py'))==locks['source'])
    zraw=safe(r.D/f'repeats-{n:02d}.json')
    z=r.c.uns(zraw);q=r.c.uns(safe(r.D/f'verification-{n:02d}.json'))
    m.check(z['last']==q['sample']==n and z['code']==r.verify() and q['sha']==sha(zraw))
    m.check(q['check_code']==locks['source'] and q['reference']==locks['director'])
    m.check(z['outcomes']==m.tag(z['history'],z['teams']))
    m.check(z['analysis']==m.evaluate(z['outcomes']))
    m.check(all(q[k]==v for k,v in arbitration(z,get()).items()))
    return z,q

def demo(empty=False):
    from test_repeats import item
    teams=list(r.c.TEAMS)
    history=[]
    for j in range(7,61):
        x={k:None for k in teams}
        if not empty and j%11!=0:
            for i in range(1+(j%4)):
                coin='ABCD'[i] if (j+i)%3 else 'EFGH'[i]
                value=97+(j*i+2*j)%7
                x[teams[i]]=item(coin,None if j%13==0 else value,99.8 if i==1 else 100,'USDC'if j%9==0 else 'USDT')
            if j==52:x.pop(teams[7])
        history.append([j,x])
    groups=m.tag(history,teams)
    test=dict(last=60,teams=teams,history=history,outcomes=groups,analysis=m.evaluate(groups),code='synthetic')
    return test,arbitration(test,get())
def stamp(i):
    return datetime.fromtimestamp(r.c.at(i-1),timezone.utc).strftime('%d %b %H:%M')
def export(schema,rows):
    stream=io.StringIO(newline='')
    w=csv.DictWriter(stream,schema.split(),lineterminator='\n')
    w.writeheader()
    for row in rows:
        for _,v in row.items():
            if isinstance(v,str):
                m.check(not v.lstrip().startswith(('+','-','=','@')) and not any(k in v for k in '\n\r\t'))
        w.writerow(row)
    return stream.getvalue().encode('utf-8-sig')
def tables(z,q):
    headers='start utc state unavailable numbers skipped baseline_pct cooldown_pct difference_pp uniform_pp vs_random_pp fixed_pp movement_pp'
    cols='start utc category symbol yes ask to_bid previous_starts quote_changed rule net_pct'
    by={row['start']:row for row in z['analysis']['records']}
    terms={row['start']:row for row in q['terms']}
    today=[];leaders=[]
    for g in z['outcomes']:
        j=g['start'];record=by.get(j);source=g['rows']
        row=dict(start=j,utc=stamp(j),state=g['state'],unavailable=' '.join(map(str,g['unavailable'])))
        if g['state']!='invalid_context':row.update(numbers=len(source),skipped=sum(x['repeat']for x in source))
        if record:
            t=terms[j];row.update(baseline_pct=record['original'],cooldown_pct=record['with_cooldown'],
                difference_pp=record['change'],uniform_pp=record['uniform'],vs_random_pp=t['relative'],
                fixed_pp=t['fixed'],movement_pp=t['movement'])
        today.append(row)
        for leader in source:
            leaders.append(dict(start=j,utc=stamp(j),category=leader['category'],symbol=leader['base']+leader['quote'],
                yes=leader['yes'],ask=leader['ask'],to_bid=leader['bid'],
                previous_starts=' '.join(str(j-d)for d in leader['distance']),quote_changed=leader['quote_switch'],
                rule='skip' if leader['repeat']else 'keep',net_pct=float(m.returns(leader)) if record else None))
    return {'Starts.csv':export(headers,today),'Picks.csv':export(cols,leaders)}
def note(z,q,tag):
    a=z['analysis'];s=a['total'];v=s['observations']
    def p(k,unit=' pp'):
        return 'unavailable' if k is None else f'{k:+.6f}'+unit
    trials=a['random']
    comp=(f"{trials['at_least']:,} out of {trials['trials']:,} random skip schedules performed at least as well as skipping repeats."
          if trials else 'No complete, populated observations were available for a control.')
    return f"""# Does skipping repeated category leaders help?

{tag}

From {stamp(9)} through {stamp(z['last'])} UTC, the rule takes each category’s original public leader and ignores it if it also led that category in either prior observation. The missing share stays in cash. The first two prior observations supply history only. The first five starts motivated the question and do not enter this comparison.

## How the result changed

Out of {s['starts']} scheduled decisions, {s['matched']} supplied a full priced selection. {s['empty']} had no pick, {s['invalid']} lacked valid decision history and {s['unpriced']} lacked one or more scheduled later prices. Each priced start has equal weight, with equal shares per original leader. No skipped weight is redistributed.

- Original after-cost mean across those starts was {p(s['original'],'%')}.
- Skip-rule after-cost mean was {p(s['with_cooldown'],'%')}.
- Skipping minus the original was {p(s['change'])}. The avoided fixed cost was {p(q['fixed'])} and the remaining movement component was {p(q['movement'])}. A skipped gain counts against the rule.
- Removing the start with the largest improvement gives {p(s['without_best'])}. The first and second fixed halves give {p(a['halves'][0]['change'])} and {p(a['halves'][1]['change'])}.
- The equal-count random omission rule has an expected improvement of {p(s['expected'])}. Skipping repeats less this expectation is {p(s['less_uniform'])}. {comp}

For priced starts, {v.get('repeat',0)} repeat observations include {v.get('repeat_negative',0)} losses avoided, {v.get('repeat_positive',0)} gains missed and {v.get('repeat_zero',0)} exact ties. {v.get('switched',0)} involve a different quote currency in at least one matching earlier observation.

## What the numbers mean

A percentage point is the difference between two percentages. Each public illustration uses 100 × (0.998 × later bid / entry ask − 1). The cost of 0.20% is applied once. With K picks and m repeats, the random comparison expects to skip m/K of the original mean return. If every pick is a repeat, skipping can improve returns on a bad day without choosing better coins than a random rule. The fixed portion of the savings is 0.20 × m/K percentage points. The movement portion includes the cost on the change in sale proceeds.

The independent review matched {q['checks']} fields. It checks each available choice of m omissions within a start and uses exact fractions to validate the control. A short market interval cannot establish a lasting benefit. These descriptions ignore trade-size restrictions. The spot observations cannot authorize swaps or verify the return a wallet would get.

## Reproduction

The kit contains the original decision rule, locked code identifiers, initial leaders, an arithmetic verifier and the normalized results. Extract it and use CPython 3.12 with the command `python -B verify.py`. The included code only reads local kit files. The output is a spot-price illustration. The recipient can verify result arithmetic from the released inputs. A file fingerprint alone cannot establish when an exchange supplied a price.
""".encode('utf8')
def list_hash(parts):
    return ''.join(f'{sha(v)}  {k}\n' for k,v in sorted(parts.items())).encode()
def bundle(parts):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w')as q:
        for name,x in sorted(parts.items()):
            m.check(Path(name).name==name)
            info=zipfile.ZipInfo(name,(2026,12,27,0,0,0));info.external_attr=0o644<<16
            q.writestr(info,x,compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
    return b.getvalue()
def build(z,q,banner=''):
    rows=tables(z,q)
    summary=r.c.dump(dict(model=z,proof=q,dates={str(j):stamp(j)for j in range(7,z['last']+1)},
                first=stamp(9),last=stamp(z['last']),label=banner or 'Public research'))
    rows.update({'Summary.json':summary,'Notes.md':note(z,q,banner)})
    tools={k:safe(HERE/k)for k in ['verify.py','repeat_math.py','sealed.json','check-lock.json','Repeats.md','Sampling.md']}
    proof=tools|rows;proof['SHA256SUMS.txt']=list_hash(proof)
    rows['Evidence.zip']=bundle(proof)
    font=base64.b64encode(safe(FONTS/'manrope.woff2')).decode()
    css=(safe(DESK/'desk.css')+safe(HERE/'repeat.css')).decode('utf8').replace('__FONT__',font)
    code=safe(HERE/'repeat.js').decode('utf8')
    links=[('Notes.md','Read the findings','Methods and interpretation'),('Starts.csv','Check each start','Costs and matching control'),
           ('Picks.csv','Check individual picks','Votes, quotes and repeat history'),('Summary.json','Full comparison','Normalized inputs and calculations'),
           ('Evidence.zip','Offline verification','Formulas, locked definitions and code'),('SHA256SUMS.txt','Check the files','SHA-256 fingerprints')]
    files=''.join(f'<a class="report" href="{key}" download><b>{title}<em>↗</em></b><small>{detail}</small></a>'for key,title,detail in links)
    page=safe(HERE/'repeat.html').decode('utf8')
    label=('<div class="contrast warn">'+banner+'</div>') if banner else ''
    for k,content in [('CSS',css),('BANNER',label),('JS',code),('FILES',files),
                     ('DATA',summary.decode('ascii').replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026'))]:
        m.check(page.count('__'+k+'__')==1)
        page=page.replace('__'+k+'__',content)
    rows['Repeats.html']=page.encode('utf8');rows['Manrope-license.txt']=safe(FONTS/'manrope-LICENSE.txt')
    rows['SHA256SUMS.txt']=list_hash(rows)
    return rows
def output(mode,arg):
    m.check(mode in ('preview','publish','verify')and (mode=='preview' or arg=='60'))
    synthetic=arg in ('sparse','mixed')
    banner='Illustrative test with invented prices' if synthetic else ('First '+str(int(arg)-8)+' of 52 starts' if arg!='60' else '')
    z,q=demo(arg=='sparse') if synthetic else data(int(arg))
    raw=build(z,q,banner)
    preview=HERE/('preview-'+arg)
    dest=preview if mode=='preview' else PUBLIC
    m.check(dest==dest.resolve());dest.mkdir(exist_ok=True)
    for k,v in raw.items():
        p=dest/k
        m.check(p==p.resolve())
        if mode!='preview':m.check(safe(preview/k)==v)
        if not p.exists() and mode!='verify':r.c.write(p,v)
        m.check(safe(p)==v)
    m.check({f.name for f in dest.iterdir()}==set(raw))
    print(mode,arg,sha(raw['Repeats.html']),sha(raw['Evidence.zip']),len(raw['Evidence.zip']))
if __name__=='__main__':output(*sys.argv[1:])
