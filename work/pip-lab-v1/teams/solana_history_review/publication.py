"""Independent receipt and release audit. No source imports or network calls."""
import argparse,hashlib,json,runpy,sys
from pathlib import Path
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
WORK=LAB.parent
STUDY=LAB/'solana_history'
FIXTURE='1fa29f4249465aa80578e0bb4adf4874ae45e8b73e3d9f258c90aed55acdec55'
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)


def protect(event,args):
    if event.startswith(('socket.','http.','urllib.','subprocess.','os.system','os.spawn')):
        raise RuntimeError('offline only')
sys.addaudithook(protect)


def digest(b):return hashlib.sha256(b).hexdigest()
f=(HERE/'Fixtures.json').read_bytes()
assert digest(f)==FIXTURE
for n,h in json.loads(f)['inputs'].items():assert digest((HERE/n).read_bytes())==h
C=SimpleNamespace(**runpy.run_path(str(HERE/'checks.py')))
need=C.check
FILES={'matrix.py','collect.py','test_matrix.py','Sources.md'}
old={'macro':WORK/'pip-eight-evidence/macro-archive',
     'classic':WORK/'pip-leap/architecture/archive','origins':WORK/'pip-leap/architecture/origins'}
folders={'producer':STUDY,'new':STUDY/'archive','team':LAB/'teams/solana_range',**old}
expected_order=[(s,m) for m in C.MONTHS for s in C.SYMBOLS]
labels={C.filename(s,m) for s,m in expected_order}


def canonical(doc):
    return (json.dumps(doc,ensure_ascii=True,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode('ascii')


def exact(a,b,label):need(canonical(a)==canonical(b),label)


def unique(seq):
    d=dict(seq)
    need(len(d)==len(seq),'duplicate JSON field')
    return d


def document(src,name,h):
    b=src.read('producer',name,8_000_000)
    need(digest(b)==h,'published pin '+name)
    d=json.loads(b,object_pairs_hook=unique)
    need(b==canonical(d),'noncanonical JSON '+name)
    return d


def audit(src,pins):
    plan=document(src,'Source-design.json',pins['source'])
    d=plan['data']
    need(type(plan['at']) is int and plan['at']>0,'design timestamp')
    exact(d['dates'],C.MONTHS,'fixed calendar')
    exact(d['groups'],{'three':C.SYMBOLS},'fixed symbols')
    need(set(d['sources'])==FILES,'producer file inventory')
    for name in FILES:
        need(digest(src.read('producer',name,8_000_000))==d['sources'][name],name+' changed')
    need(digest(src.read('team','Seal.json',8_000_000))==d['code'],'protocol seal')
    need(type(d['found'])==dict and set(d['found'])<=labels,'reused slots')
    downloads=document(src,'Downloads.json',pins['downloads'])
    prepared=document(src,'Prepared.json',pins['prepared'])
    need(downloads['pin']==pins['source'] and downloads['count']==99 and
         type(downloads['count']) is int and type(downloads['files']) is list,'transfer pin or count')
    need(plan['at']<=downloads['start'],'lock sequence')
    need([(r['symbol'],r['month']) for r in downloads['files']]==expected_order,'missing, duplicate or misordered slot')
    index={}
    expected_local=set()
    for slot in downloads['files']:
        name=C.filename(slot['symbol'],slot['month'])
        index[name]=slot
        reused=d['found'].get(name)
        if reused is None:need(slot['folder']=='new','unsealed reuse')
        else:need(slot['folder']==reused['folder'] and slot['folder'] in old,'reuse folder')
        expected_local.add(name+'.json')
        need(src.read('new',name+'.json',65536)==canonical(slot),'sidecar differs from transfer record')
        if slot['status']=='verified':
            need(set(slot)=={'symbol','month','status','folder','info'},'verified key set')
            if not reused:expected_local.update((name,name+'.CHECKSUM'))
        else:
            need(not reused and slot['status']=='missing' and type(slot['http'])==int and slot['http']==404
                 and slot['missing'] in ('archive','checksum'),'unconfirmed absence')
            need(set(slot)=={'symbol','month','status','folder','http','missing'},'absence key set')
    need(src.names()==expected_local,'published archive inventory')
    receipts={}
    def fetch(symbol,month):
        name=C.filename(symbol,month)
        slot=index[name]
        if slot['status']=='missing':return slot['missing']
        loc=slot['folder']
        proof=src.read(loc,name+'.CHECKSUM',256)
        body=src.read(loc,name,C.ZIP_LIMIT)
        if loc!='new':
            exact(d['found'][name],dict(folder=loc,sha256=digest(body),proof=digest(proof)),'reuse pin')
        receipts[name]=[(name+'.CHECKSUM',200,len(proof),digest(proof)),(name,200,len(body),digest(body))]
        return body,proof
    result=C.readout(src.lines(),fetch)
    expected=[]
    missing=[]
    for name,row in index.items():
        if row['status']=='missing':
            missing.append(name)
            proof_missing=row['missing']=='checksum'
            expected.append((name+'.CHECKSUM',404 if proof_missing else 200,None,None))
            if not proof_missing:expected.append((name,404,None,None))
        else:
            exact(result['months'][name],row['info'],'rebuilt monthly metadata '+name)
            if row['folder']=='new':expected.extend(receipts[name])
    transfer=C.audit_trail(downloads['trail'],expected,downloads['start'],downloads['end'])
    rebuilt=result['csv']
    if 'output' in pins:need(rebuilt['sha256']==pins['output'],'external output pin')
    expected_prepared=dict(source=pins['source'],downloads=pins['downloads'],code=d['code'],
        groups=dict(three=dict(file='three.csv',sha256=rebuilt['sha256'],length=rebuilt['length'],
                               coverage=result['coverage'])))
    exact(expected_prepared,prepared,'prepared digest, byte count or coverage')
    transfer.update(reused=len(d['found']),missing=missing,verified=len(receipts),
                    start_ns=downloads['start'],end_ns=downloads['end'])
    # Summaries never persist prices. All gap ranges use half-open UTC seconds.
    calendar={}
    for symbol,meta in result['quality'].items():
        runs=meta['missing_ranges_half_open']
        lo=C.FIRST
        hi=C.STOP
        if runs and runs[0][0]==lo:lo=runs[0][1]
        if runs and runs[-1][1]==hi:hi=runs[-1][0]
        calendar[symbol]=dict(first=lo if lo<hi else None,last=hi-C.H if lo<hi else None,
            largest_missing_run_hours=max(((b-a)//C.H for a,b in runs),default=0))
    return dict(pins=pins,method=d['code'],producer=d['sources'],transfers=transfer,
                usable_span=calendar,computed=result,day_count=(C.STOP-C.FIRST)//86400)


class Published:
    """Instantiate only for the explicitly released and pinned public study."""
    def safe(self,folder,name,cap):
        need(folder in folders and Path(name).name==name,'unexpected path')
        p=folders[folder]/name
        need(p.resolve()==p and not p.is_symlink() and p.is_file() and 0<p.stat().st_size<=cap,'file bounds '+name)
        return p
    def read(self,folder,name,cap):
        p=self.safe(folder,name,cap)
        with p.open('rb') as f:b=f.read(cap+1)
        need(len(b)==p.stat().st_size<=cap,'changed file')
        return b
    def names(self):
        d=folders['new']
        need(d==d.resolve() and d.is_dir() and not d.is_symlink(),'cache path')
        return {p.name for p in d.iterdir()}
    def lines(self):
        p=self.safe('producer','three.csv',12_000_000)
        with p.open('rb') as f:
            while row:=f.readline(161):yield row


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--released',action='store_true',required=True)
    for tag in ('source','downloads','prepared','output'):parser.add_argument('--'+tag,required=tag!='output')
    parser.add_argument('--record',action='store_true')
    opts=parser.parse_args()
    pins={k:getattr(opts,k) for k in ('source','downloads','prepared','output') if getattr(opts,k)}
    need(len(pins)>=3 and all(C.CODE.fullmatch(h) for h in pins.values()),'SHA-256 pins required')
    result=audit(Published(),pins)
    result.update(checker=digest(Path(__file__).read_bytes()),fixtures=FIXTURE,scope='released public kline inputs only')
    b=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    dest=HERE/'Review.json'
    if opts.record:
        with dest.open('xb') as f:f.write(b)
    need(dest.read_bytes()==b,'review changed')
    print('Review',digest(b))
    print('Transfers',result['transfers'])
    print('Calendar',result['computed']['coverage'],result['computed']['missing_bits'])
    print('Published CSV',result['computed']['csv'])


if __name__=='__main__':main()
