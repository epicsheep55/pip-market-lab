"""Verify the sealed comparison. Optional tests exercise a new temporary copy."""
import hashlib,sys,json,os,subprocess
from decimal import Decimal as D
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ARCHIVE='a562b71e5e02afac0e2831b99afe9bb9a4b8b6d4a007125e445eb7502ddd19e2'
PATCH='793a4d00578123eea160f29816c25670ce549266d1465b270405bc7f22c771bb'
SAMPLE='ea84503c5a249dfec9f5153236e84954185ff459b971617efd17d433c249b757'
WATCH='bcd67b1f5616c98c64d4d24a0f5c64b245a562146f7e5bd99bd5feecc7270e0a'
EXPECTED={'stage.py','request_test.py','Pip-source.zip','Block-0.json','Notes.md','verify.py','Checks.json','test_lab.py','basis.txt','grid.txt','probe.txt','observer.diff','Readme.txt'}
def need(test):
    if not test:raise ValueError("Reference evidence failed validation")
def get(name):
    need(name in EXPECTED or name=='SHA256SUMS')
    p=ROOT/name
    need(p.is_file() and p.resolve()==p and not p.is_symlink() and p.stat().st_size < 2500000)
    return p.read_bytes()
def sha(data):return hashlib.sha256(data).hexdigest()
def proof():
    lines=''.join(sha(get(f))+'  '+f+'\n' for f in sorted(EXPECTED))
    need(lines.encode()==get('SHA256SUMS'))
    need(sha(get('Pip-source.zip'))==ARCHIVE and sha(get('Block-0.json'))==SAMPLE)
    need(sha(get('observer.diff'))==PATCH and sha(get('stage.py'))=='89728fcf8101493eb71672c4ea65b3cd73a901abbd51cde6f8945f9b8bfc1863')
    need(sha(get('basis.txt'))=='70b56194cb7be452a24000769db1dcc7e1bb17cc75073b04c4e350b8476c4e16')
    need(sha(get('test_lab.py'))=='7799a85ccafc6f679dc7a16a7ddf16e16d74215cc13f9ca8c293a84eac88a6b4')
    need(sha(get('request_test.py'))=='fe1cc00d7f31446c1336e56f3d4e78d4a0cf481a163fcdea408245826413d0e9')
    need(sha(get('probe.txt'))=='bd9df1e2cbc037950adc5a4945200037066cf44b9657ea3a2688187452d4152d')
    need(sha(get('grid.txt'))=='ff0777a19491d03bb23299175968d3318ef5147c1e1f228c9f32978d49991bcb')
    # Run the exact original harness in an isolated namespace. Only the input archive path differs.
    import types
    original=b"SOURCE=BASE.parents[3]/'outputs/Pip-Markets/Reliability/Pip-source.zip'"
    script=get('stage.py')
    need(script.count(original)==1)
    script=script.replace(original,b"SOURCE=BASE/'Pip-source.zip'")
    m=types.ModuleType('stage')
    m.__file__=str(ROOT/'stage.py')
    sys.modules['stage']=m
    exec(compile(script,m.__file__,'exec'),vars(m))
    old,new,change=m.bundle()
    need(len(new)==len(old)==329 and sha(new['live/watch.py'])==WATCH and change.encode()==get('observer.diff'))
    need(sha(new['agents/trade.py'])=='905f23445b65e40a230ac2cdc55e79c6254448a8f67243a424402aea89933862')
    need({s for s in new if old[s]!=new[s]}=={'live/watch.py','agents/trade.py'})
    obs=json.loads(get('Block-0.json'))['data']
    need(obs['complete'] and obs['observed']['n']==1556 and obs['observed']['priced']==232)
    sizes=obs['ledger']['price_sizes']['all_pairs']
    need(sizes==dict(quotes=232,different=220,same=12,**{'420000':89,'620000':131,'820000':12}))
    need(sum(sizes[str(x)]for x in (420000,620000,820000))==sizes['quotes'] and sizes['different']==89+131)
    need([D('0.62')*D('0.95')+2*D(x)for x in ('0.02','0.03','0.003')]==[D('0.629'),D('0.649'),D('0.595')])
    need(D('0.42')*D('.95')+2*D('.03')==D('0.459') and D('.66')-2*D('.02')==D('.62'))
    for cents,fee,screen,gain in [(620000,20000,629000,660001),(420000,30000,459000,480001),
                                   (620000,30000,649000,680001),(620000,3000,595000,626001)]:
        need((screen-2*fee)*100==cents*95 and gain-1==cents+2*fee)
    need(717309*1000<626000*1000+1521825*60<717310*1000)
    need(json.loads(get('Checks.json'))=={
        'scope':'isolated synthetic checks only','release_files':329,'released_tests':2171,
        'observer_tests':36,'combined_suite':2207,'http_checks_per_variant':5,
        'installed_targets_cents':[50,75,82],'candidate_targets_cents':[42,62,82],
        'amount_example_cents':828,'deployed':False,'quotes_reused':0,
        'old_reference_reviews':1556,'complete_price_pairs':232,'different_sizes':220})
    print('Verified public source, two-file change, 1,556 review counts and four cost examples. No installation.')
    return m
if __name__=='__main__':
    mode=sys.argv[1:]
    need(mode in ([],['--tests'],['--suite']))
    stage=proof()
    if mode:
        stage.execute('original')
        stage.execute('focused' if mode==['--tests']else 'suite')
        scope={'__name__':'request_test','__file__':str(ROOT/'request_test.py')}
        exec(compile(get('request_test.py'),scope['__file__'],'exec'),scope)
        for name in ('original','focused'):scope['run'](name)
        print('Finished the isolated tests for both versions.')
