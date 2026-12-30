"""Differential test of Python fraction and browser integer implementations."""
from bound import *
import os,subprocess,shutil,random
def batch(items):
    src="""const c=require('./logic.js'),fs=require('node:fs');
    const data=JSON.parse(fs.readFileSync(0,'utf8'));
    const out=data.map(k=>{
      let t=c.calculate(k);let v={};
      for (const [name,x]of Object.entries(t))v[name]=String(x);
      v.edge=c.priceCeiling(k);
      return v
    });process.stdout.write(JSON.stringify(out))"""
    opts=dict(input=json.dumps([asdict(x)for x in items]).encode(),cwd=BASE,timeout=16)
    flat=json.loads(subprocess.check_output([shutil.which('node'),'-e',src],**opts))
    need(len(flat)==len(items))
    seen=Counter()
    for x,j in zip(items,flat):
        c=j.pop('edge')
        need(99<=c<=15000)
        if c>=100:need(quote_room(replace(x,sol=c))['state']=='unknown')
        if c<15000:need(quote_room(replace(x,sol=c+1))['state']!='unknown')
        p=quote_room(x);seen[p['state']]+=1
        e={}
        for k,v in p.items():
            if k=='maximum_sol':e['limitCents']=str(math.floor(v))
            elif type(v) is F:
                u=v*10000000
                need(u.denominator==1,k)
                e[k]=str(u.numerator)
            else:e[k]=str(v)
        need(e==j,(x,{k:(e.get(k),j.get(k))for k in set(e)|set(j) if e.get(k)!=j.get(k)}))
    return seen
def samples():
    for a in itertools.product([420000,620000,820000],[100,2000,6129,6200,7920,7921,15000],[9950,9998,10000,10050],[620,820,828],
                 [5000,50000],PROGRAMS,CASES):yield Case(*a)
    for x in paper():
        u=Case(**x['case'])
        for p in CASES:yield replace(u,opening=p)
    r=random.Random(49)
    for i in range(6500):
        yield Case(r.randint(420000,820000),r.randint(100,15000),r.randint(9950,10050),r.randint(420,828),
                   r.randint(5000,50000),r.choice(list(PROGRAMS)),r.choice(CASES))
if __name__=='__main__':
    it=iter(samples());st=Counter()
    while u:=list(itertools.islice(it,950)):
        st+=batch(u)
    print('match',sum(st.values()),dict(st))
    print('prior',calibration())
