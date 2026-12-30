"""One manual PIP-622 operation. No automatic start, session, user account or retry."""
import asyncio
from pathlib import Path
import sys,json,runpy,re,hashlib,time
from datetime import datetime,timezone

H=Path(__file__).resolve().parent
ROOT=H.parents[2]
EXPECTED=set(["Plan.md","Sources.json","scanner.py","dispatcher.py","receipt.py","controls.py","../../market/fifty/independent.py","../../signal/fifty/independent.py","../../routes/fifty/independent.py","../../../live33/fixed/operator/trial03.json","Controls.md","once.py","rehearse.py"])
SCOPE='PIP-622 reference 500000, 74bps, 30s, no grants'
def need(c):
    if not c:raise ValueError('public reference check withheld')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def safe(rel):
    p=(H/rel).resolve(strict=True)
    need(p.is_relative_to(ROOT) and p.is_file() and not (H/rel).is_symlink())
    return p
def open_gate(tag,pin):
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12))
    need(re.fullmatch('run[0-9]{2}',tag) and re.fullmatch('[0-9a-f]{64}',pin))
    need(not (H/'STOP').exists() and not (H/'one').exists() and H==Path.cwd().resolve()/'sprint50/operator/fifty')
    release=safe(tag+'/Pass.json')
    raw=release.read_bytes()
    need(hashlib.sha256(raw).hexdigest()==pin)
    test=json.loads(raw)
    need(test['synthetic'] is True and test['network']==test['orders']==test['market_credit']==0 and test['tests']==26)
    need(set(test['code'])==EXPECTED and all(sha(safe(n))==d for n,d in test['code'].items()))
    def file(name):return safe(tag+'/'+name)
    need(sha(file('Start.json'))==test['setup'] and sha(file('Tests.json'))==test['outcomes'])
    begin=json.loads(file('Start.json').read_bytes())
    need(begin['code']==test['code'] and datetime.fromisoformat(begin['started'])<datetime.fromisoformat(test['closed'])<=datetime.now(timezone.utc))
    test_code=runpy.run_path(str(safe('rehearse.py')))
    need(test_code['validate'](json.loads(file('Tests.json').read_bytes())) and test_code['sources']()==test['code'])
    rd=runpy.run_path(str(safe('receipt.py')))
    v=runpy.run_path(str(safe('scanner.py')))
    need(v['disarmed']() and v['METHODS']==['Order'] and v['REFERENCE']['funded'] is False and
        v['REFERENCE']['reference_only'] is True and v['REFERENCE']['cash']==v['REFERENCE']['equity']==10.)
    need(v['sha'](H/'Plan.md')==test['code']['Plan.md'] and test_code['sources']()==test['code'])
    need(not (H/'STOP').exists() and not (H/'one').exists())
    return v,rd,dict(scope=SCOPE,protocol=test['code'],pass_sha256=pin,pass_name=tag,
                     synthetic=False,authority=False,orders=0,bps=74,reference_micro=500000,
                     screens=1,requires_complete_discovery=True,prior_replays=0,network_retries=0)

async def one(v,rd,pre):
    dest=H/'one'
    need(v['disarmed']() and not (H/'STOP').exists())
    dest.mkdir(exist_ok=False)
    sealed=v['us']()
    start=(sealed//1000+5001)*1000
    pre.update(sealed_us=sealed,start_us=start,until_us=start+30_000_000)
    digest=v['store'](dest/'Research.json',pre)
    need(v['disarmed']() and digest==sha(dest/'Research.json') and not rd['external_stop'](dest))
    h=v['httpx']
    backend=h.AsyncHTTPTransport(verify=True,retries=0,trust_env=False,proxy=None,http2=False,
        limits=h.Limits(max_connections=7,max_keepalive_connections=6,keepalive_expiry=15))
    need(v['us']()<start and v['disarmed']() and all(sha(safe(n))==d for n,d in pre['protocol'].items()))
    print('Registered',digest,flush=True)
    out,status=await rd['collect'](v,dest,pre,backend,synthetic=False)
    need(status==sha(dest/'Outcome.json') and v['disarmed']() and not out['orders'] and not out['market_credit'])
    print('Closed',status,'hold',out['hold'],'checks',out['entry_requests'],out['sale_requests'],
          'diagnostic pairs',out['diagnostic_pairs'],'credit',out['market_credit'],'orders',out['orders'])

if __name__=='__main__':
    try:
        need(len(sys.argv)==4 and sys.argv[1] in ('check','observe'))
        v,rd,pre=open_gate(*sys.argv[2:])
        if sys.argv[1]=='check':print('Checks passed. No requests or registration.')
        else:asyncio.run(one(v,rd,pre))
    except BaseException as error:
        # Keep customer, wallet, request, provider and host content out of logs.
        print('Withheld',type(error).__name__,'after registration' if (H/'one').exists() else 'before registration')
        raise SystemExit(1) from None
