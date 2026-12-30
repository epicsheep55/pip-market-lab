"""Offline attachment and consistency check of PIP-225 source notes and results."""
import sys,pathlib,urllib.parse,re,json,hashlib,subprocess,csv,io
from decimal import Decimal
ROOT=pathlib.Path(__file__).resolve().parent
def check(ok):
    if not ok:raise ValueError('unexpected release')
def digest(b):
    return hashlib.sha256(b).hexdigest()
def verify():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    pin='575976569ab215fd87d7f201d7f0c0145ef38d3d207725efba4f38e99a3aae3c'
    files={}
    for f in ROOT.rglob('*'):
        if not f.is_file() or f==ROOT/'Release.json':continue
        k=f.relative_to(ROOT).as_posix()
        check(f.resolve()==f and f.suffix in {'.md','.csv','.json','.py'})
        files[k]=f.read_bytes()
    check(digest(files['check/Agreement.json'])==pin)
    proof=json.loads(files['check/Agreement.json'])
    check(proof['rows']==71 and proof['data_fields']==698 and proof['challenge_rejections']==15 and proof['differences']==0)
    check(digest(files['Receipts.json'])==proof['lead_manifest'])
    check('check/Signoff.md'in files)
    for name in ['ibkr/Evidence.md','alpaca/Evidence.md','check/Challenge.md','README.md','Plan.md','check/Signoff.md']:
        check(len(files[name])>100)
    traces={}
    for cmd in [['illustrate.py','verify'],['check/verify.py'],['check/spot_checks.py']]:
        data=subprocess.run([sys.executable,'-B','-I','-S',*cmd],check=True,stdout=subprocess.PIPE,cwd=ROOT).stdout
        traces[cmd[0]]=digest(data.replace(b'\r\n',b'\n'))
    hosts={'alpaca.markets','docs.alpaca.markets','files.alpaca.markets','www.interactivebrokers.com','www.investor.gov','www.new.isa.gov.il','www.sec.gov'}
    places=set()
    internal=external=0
    for k,b in files.items():
        if not k.endswith('.md'):continue
        for target in re.findall(r'\]\(([^)\r\n]+)\)',b.decode('utf-8')):
            u=urllib.parse.urlsplit(target)
            if u.scheme:
                check(u.scheme=='https' and u.netloc in hosts)
                places.add(target)
                external+=1
            else:
                check(not u.netloc and not u.query)
                p=((ROOT/k).parent/urllib.parse.unquote(u.path)).resolve()
                check(p.is_relative_to(ROOT) and p.relative_to(ROOT).as_posix()in files)
                internal+=1
    doc=files['README.md'].decode()
    flat=list(csv.DictReader(io.StringIO(files['Flat.csv'].decode())))
    for k in ('Standard','Stress','Low'):
        r=next(s for s in flat if s['case']==k and s['shares']=='10' and s['orders_per_side']=='1')
        cells=next(ln for ln in doc.splitlines() if ln.startswith('| '+k+',')).split('|')[2:6]
        check(len(cells)==4)
        for val,num in zip(cells,['base_per_side','allowance_per_side','buy_debit','round_trip_net']):
            check(Decimal(val.strip().strip('$').replace(',',''))==abs(Decimal(r[num])))
    output=dict(study='PIP-225',purpose='Research input comparison only. Public link hosts checked offline. No paid or broker operations.',
      owners=['invest_infrastructure','ibkr','alpaca','skeptic'],ledger=proof['verified'],fields=698,
      cases=71,differences=0,changed_fixture_rejections=15,markdown_cost_cells=12,
      verified_local_links=internal,external_public_links=external,distinct_external=len(places),
      recomputed_outputs=traces,files={k:digest(b)for k,b in files.items()})
    return (json.dumps(output,sort_keys=True,indent=2)+'\n').encode('ascii')
if __name__=='__main__':
    check(sys.argv[1:]in [['build'],['verify']])
    b=verify()
    path=ROOT/'Release.json'
    if sys.argv[1]=='build':
        with path.open('xb')as out:out.write(b)
    check(path.read_bytes()==b)
    d=json.loads(b)
    print('files',len(d['files']),'internal',d['verified_local_links'],'external',d['external_public_links'],'distinct external',d['distinct_external'],'digest',digest(b))
