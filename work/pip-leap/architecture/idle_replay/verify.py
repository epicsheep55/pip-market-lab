"""Verify the sealed comparison. Optional tests exercise a new temporary copy."""
import hashlib,sys,json,os,subprocess
from decimal import Decimal as D
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ARCHIVE='a562b71e5e02afac0e2831b99afe9bb9a4b8b6d4a007125e445eb7502ddd19e2'
PATCH='5dcc8853fb847541c0a16c7aa74e124db2ed03fe68f82ec70a42705449528270'
SAMPLE='ea84503c5a249dfec9f5153236e84954185ff459b971617efd17d433c249b757'
WATCH='4d3a388efb9f27948463f599a3abc94ea621e2ba26b135151ebca5f1cb57f28c'
EXPECTED={'stage.py','request_test.py','Pip-source.zip','Block-0.json','Notes.md','verify.py','Checks.json','test_lab.py','basis.txt','observer.diff','Readme.txt'}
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
    need(sha(get('observer.diff'))==PATCH and sha(get('stage.py'))=='8586267c9e2f4f4e5a86d92db49edf8becf0dab146f68b6875a72ecffd56ed9b')
    need(sha(get('basis.txt'))=='1885957bccea15e2cbadfaee972e3bee5d55270a453e0e7852fb0020cbeb1542')
    need(sha(get('test_lab.py'))=='f1a686e4a3a7ab185f43cfcd693891255657f2130b672ee6d4c90e7d5d031fce')
    need(sha(get('request_test.py'))=='d59082150bd267684c611a8a22dff0600e866fffc70d1002e7c57b1759bbae91')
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
    obs=json.loads(get('Block-0.json'))['data']
    need(obs['complete'] and obs['observed']['n']==1556 and obs['observed']['priced']==232)
    sizes=obs['ledger']['price_sizes']['all_pairs']
    need(sizes==dict(quotes=232,different=220,same=12,**{'420000':89,'620000':131,'820000':12}))
    need(sum(sizes[str(x)]for x in (420000,620000,820000))==sizes['quotes'] and sizes['different']==89+131)
    need([D('0.62')*D('0.95')+2*D(x)for x in ('0.02','0.03','0.003')]==[D('0.629'),D('0.649'),D('0.595')])
    need(json.loads(get('Checks.json'))=={
        'scope':'isolated synthetic checks only','release_files':329,'released_tests':2171,
        'observer_tests':21,'combined_suite':2192,'http_checks_per_variant':3,
        'installed_targets_cents':[50,75,82],'candidate_targets_cents':[42,62,82],
        'amount_example_cents':828,'deployed':False,'quotes_reused':0,
        'old_reference_reviews':1556,'complete_price_pairs':232,'different_sizes':220})
    print('Verified public source, one-file change, 1,556 review counts and three cost examples. No installation.')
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
