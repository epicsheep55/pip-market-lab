"""Prepare a local replay download. Exposes only public study data."""
from verify import HERE,FILES,get,ok,verify,cases,manifest,sha,check_files
from measure import BANKS,read,encode
from fractions import Fraction as F
from pathlib import Path
import io,tempfile,zipfile,sys,contextlib,json
DESK=HERE.parents[3]/'outputs/Pip-Leap/Desk'
def serialized(value):
    return (json.dumps(value,sort_keys=True,allow_nan=False,indent=2)+'\n').encode()
def to_display(result):
    cards=[]
    def val(x):
        if x is None:return None
        return round(float(F(x)),8)
    for sheet in result['sheets']:
        a,b=sheet['amounts']
        costs=[]
        for k,row in enumerate(sheet['summary']):
            s=row['positive'];n=row['same_prices'];pos=s.get('both',0)
            adjusted=[pos+s.get(t,0)for t in ('smaller_only','larger_only')]
            affordable=[]
            for side in ('small','large'):
                kept=[p[side]['tests'][k]for p in sheet['rows'] if p['comparisons'][k]['priced']=='both' and p[side]['tests'][k]['with_deposit']is True]
                affordable.append(dict(priced=len(kept),positive=sum(F(m['bps'])>0 for m in kept)))
            costs.append(dict(charge=row['fee'],windows=row['windows'],priced=n,planned=row['planned'],positive=adjusted,
                medians=[val(row['small']),val(row['large'])],fraction=[val(row['middle_delta']),val(row['middle_charge'])],
                opposite=[s.get('smaller_only',0),s.get('larger_only',0)],cap=row['cap'],affordable=affordable))
        cards.append(dict(pair=[a//10000,b//10000],costs=costs))
    return cards
def wrap():
    f={n:get(DESK.parent/c/n)for c,n,h,i in BANKS}
    for item in FILES:
        if item not in f and item!='Cases.csv':f[item]=get(HERE/item)
    f['Cases.csv']=cases(read(f['Results.json']))
    f['SHA256SUMS']=manifest(f)
    with tempfile.TemporaryDirectory()as t:
        q=Path(t).resolve()
        for k,b in f.items():(q/k).write_bytes(b)
        check_files(q)
    with contextlib.redirect_stdout(io.StringIO()):v=verify(f)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w')as z:
        for k,b in sorted(f.items()):
            info=zipfile.ZipInfo(k,(2026,12,27,19,0,0))
            info.create_system=3;info.external_attr=0o100644<<16
            z.writestr(info,b,zipfile.ZIP_DEFLATED,compresslevel=8)
    payload=buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(payload))as z:
        ok(z.testzip()is None and len(z.namelist())==len(f)and all(z.read(k)==b for k,b in f.items()))
    return {'Same-prices.zip':payload,'Sizes.json':serialized(dict(cards=to_display(v),source=sha(payload),inputs=v['inputs']))}
def save(where,checks,publish):
    ok(where.is_dir()and where.resolve()==where)
    for n,b in checks.items():
        p=where/n
        ok(p.resolve()==p and not p.is_symlink())
        if publish and not p.exists():
            with p.open('xb')as f:f.write(b)
        ok(get(p)==b)
    print(where.name,[(k,sha(b))for k,b in checks.items()])
def run(mode):
    ok(mode in ('stage','publish','verify'))
    checks=wrap()
    folder=HERE/'stage'
    if mode=='stage':folder.mkdir(exist_ok=True)
    save(folder,checks,mode=='stage')
    if mode!='stage':save(DESK,checks,mode=='publish')
if __name__=='__main__':run(sys.argv[1])
