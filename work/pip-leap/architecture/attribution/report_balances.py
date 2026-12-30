"""Create a local report. No runtime requests, wallet connection or external dependency."""
from verify_balance import *
import sys,base64,zipfile,time
from copy import deepcopy

OUT=ROOT.parents[3]/'outputs/Pip-Leap'
APP=ROOT.parents[2]/'pip-marks/dashboard/web'
WORK=ROOT.parent/'affordability'

def page(d,fixture=False):
    data=deepcopy(d)
    data['scheduled']=[CLOCK[i]for i in range(3,10)]
    for group in ('carry','reset'):
        for path in data[group]['paths']:
            for r in path['rows']:
                if r.get('delta'):r['end_cents']=cents(r['delta']['idle_end'])
    raw=read(ROOT/'balance.html').decode()
    css=read(ROOT.parent/'weekly'/'reader.css').decode()+'\n'+read(ROOT/'balance.css').decode()
    css=css.replace('__FONT__',base64.b64encode(read(APP/'manrope.woff2')).decode())
    links='<a href="Balances.csv">All cases ↓</a><a href="Study.md">Study rules</a><a href="Readme.md">Guide</a><a href="Balance-kit.zip">Replay files ↓</a>'
    foot='7 fixed intervals · 12 separate cases · No wallet access'
    for k,v in [('STATUS','Example · test numbers'if fixture else 'Public prices · no orders'),
                ('FOOT','Constructed test only' if fixture else foot),
                ('LINKS',''if fixture else links),('CSS',css),('JS',read(ROOT/'balance.js').decode()),
                ('DATA',encode(data).decode().replace('<','\\u003c'))]:
        token='__'+k+'__'
        require(raw.count(token)==1,k)
        raw=raw.replace(token,v)
    require(not any(c in raw for c in ('https:','http:','fetch(','WebSocket','XMLHttpRequest')),'network')
    return raw.encode()

def write(folder,parts,mode):
    require(mode in ('fixture','preview','publish','verify') and folder==folder.resolve(),'target')
    if mode!='verify':folder.mkdir(exist_ok=True)
    for k,v in parts.items():
        file=folder/k
        require(file.resolve()==file and Path(k).name==k,'file')
        if mode=='fixture':file.write_bytes(v)
        elif not file.exists()and mode!='verify':
            with file.open('xb')as f:f.write(v)
        require(read(file)==v,'different '+k)
    require(set(f.name for f in folder.iterdir())==set(parts),'extra files')

def checksums(parts):
    return ''.join(digest(v)+'  '+k+'\n' for k,v in sorted(parts.items())).encode()

def pack(files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for k,b in sorted(files.items()):
            require(Path(k).name==k,'kit path')
            info=zipfile.ZipInfo(k,(2026,12,27,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,b)
    return buf.getvalue()

def build(n,mode):
    require(3<=n<=9 and (mode=='preview'or mode in ('publish','verify')and n==9),'stage')
    require(time.time()>CLOCK[n]+1020,'not closed')
    path=WORK/('run-'+str(n))/'Cost.json'
    data=read(path)
    if mode!='preview':require(read(OUT/'Entry'/'Cost.json')==data,'different release')
    if mode=='preview':
        sys.path.insert(0,str(WORK))
        import cost_replay as cost
        require(cost.compact(cost.capture(n))==data,'price reconstruction')
    z=result(data,n)
    kit={name:read(ROOT/name)for name in ('Study.md','Readme.md','inventory.py','test_inventory.py',
            'recount.py','verify_balance.py','Formula.json','Plan.json')}
    kit.update({'Balances.csv':table(z),'Balances.json':encode(z),'Cost.json':data})
    kit['Checksums.txt']=checksums(kit)
    site={k:v for k,v in kit.items()if not k.endswith('.py')and k not in ('Checksums.txt','Cost.json')}
    site['Balance-kit.zip']=pack(kit)
    site['Balance.html']=page(z)
    site['Manrope-license.txt']=read(APP/'manrope-LICENSE.txt')
    site['SHA256SUMS.txt']=checksums(site)
    write(ROOT/('stage-'+str(n)),site,'preview'if mode=='preview'else 'verify')
    if mode!='preview':write(OUT/'Balance',site,mode)
    print(n,mode,digest(site['Balances.json']),z['reset']['count'],z['reset']['different'],
          z['carry']['count'],z['carry']['resolved'])

def fixtures():
    from test_inventory import mock,omit
    samples=[mock(),mock(3,p=62,q=59,change=9000),mock(9,p=86),mock(9,p=60,q=65,change=-120000)]
    omit(samples[0],4)
    omit(samples[0],8,'sale',token='PYTH',style='bridge')
    samples[0]['openings'][6].update(end=None,exit_reason='missing')
    for i,d in enumerate(samples):
        z=result(encode(d),d['through'])
        write(ROOT/('fixture'+str(i)),{'Balance.html':page(z,True),'Balances.json':encode(z)},'fixture')
        print(i,z['reset']['count'],z['carry']['count'])

if __name__=='__main__':
    if sys.argv[1:]==['test']:fixtures()
    else:build(int(sys.argv[1]),sys.argv[2])
