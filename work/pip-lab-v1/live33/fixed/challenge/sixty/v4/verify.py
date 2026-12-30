"""Reproduce the offline authority review. observe.py is parsed only."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[2]
OP=FIXED/'operator/sixty'
OLD='60ab48a57bcfef66a9cc5b13093f19a36caaff8b5af3998082364a6d8bd0c1ae'
CODE='c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f'
LAUNCH='93f7c0add6d5fe2d07dc0389f6b0b7e50e759595b769fd4886f0e138ca9fbfa4'
PRIOR='0f5d66270a4cec905b1d4e9ca157c63f89e01069b0797fceff1fad9733187c58'
def sha(p):return sha256(p.read_bytes()).hexdigest()
def lit(tree,key):
    return ast.literal_eval(next(x.value for x in tree.body if isinstance(x,ast.Assign) and x.targets[0].id==key))
def methods(tree):
    kinds=(ast.FunctionDef,ast.AsyncFunctionDef)
    d={x.name:ast.dump(x) for x in tree.body if isinstance(x,kinds)}
    for cl in (x for x in tree.body if isinstance(x,ast.ClassDef)):
        d.update({cl.name+'.'+x.name:ast.dump(x) for x in cl.body if isinstance(x,kinds)})
    return d

def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Requires isolated Python 3.12 -I -S')
    assert sha(OP/'observe.py')==LAUNCH and sha(OP/'reader.py')==OLD and sha(OP/'v4.py')==CODE
    assert sha(HERE.parent/'Receipt.json')==PRIOR
    a=ast.parse((OP/'reader.py').read_bytes())
    b=ast.parse((OP/'v4.py').read_bytes())
    before,after=methods(a),methods(b)
    assert before.keys()==after.keys()
    delta=sorted(k for k in after if before[k]!=after[k])
    assert delta==['Attempt.receive','Fence.handle_async_request','Fence.transmit','Study.collect','Study.item_data','is_valid']
    src=lit(b,'SOURCES')
    assert len(src)==8 and json.loads((OP/'Sources.json').read_bytes())=={k:sha(FIXED/p) for k,p in src.items()}
    launch=(OP/'observe.py').read_text(encoding='utf-8')
    pins=lit(ast.parse(launch),'PIN')
    assert set(pins)=={'v4.py','controls4.py','Sources.json','Plan.md'}
    assert all(sha(OP/n)==h for n,h in pins.items())
    for mark in ("hashlib.sha256(raw).hexdigest()==sys.argv[2]","g['launcher']==sha(Path(__file__)) and g['pins']==PIN",
                 "g['eligible'] is True and g['trade_permission'] is False and g['external_attempts']==0",
                 "g['cases']==16 and g['wrong_branches']==[] and g['late']==0",
                 "sorted(g['checks'])==['authority','denominator','timing','trace']",
                 "claim['accepted'] is True and len(claim['proof'])>=1",
                 "file.is_relative_to(BASE) and file.is_file() and sha(file)==digest","sha(H/name)==digest",
                 "x['obj'](g['release'])==x['obj'](pre) and x['disarmed']()",
                 "dest.mkdir(exist_ok=False)","receipt==sha(dest/'Research.json')",
                 "not (dest/'STOP').exists() and not (H/'STOP').exists()",
                 "retries=0,trust_env=False,verify=True","x['us']()<pre['start_us'] and x['disarmed']()"):
        assert mark in launch
    def get(name):return runpy.run_path(str(HERE/name))
    account=get('account.py')['verify']()
    orders=get('orders.py')['verify']()
    assert account['reader']==orders['reader']==CODE
    child=get('actual.py')['run_child']
    traces=child('actual')
    pressure=child('pressure')
    frac=child('fractional')
    assert len(traces)==21 and len(pressure['cases'])==12
    assert all(x['external_requests']==0 for x in (orders,account,pressure,frac))
    return dict(accepted=True,scope='Offline source inspection and synthetic authority checks only',
                launcher_executed=False,preflight_inspected=False,external_requests=0,trade_permission=False,
                baseline=OLD,reader=CODE,launcher=LAUNCH,prior_receipt=PRIOR,changed_methods=delta,pins=pins,
                tests={p.name:sha(p) for p in sorted(HERE.glob('*.py'))},
                account=account,orders=orders,timing=traces,final_gate=pressure,fractional=frac)
def encode():
    return (json.dumps(replay(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
if __name__=='__main__':
    data=encode()
    assert data==(HERE/'Authority.json').read_bytes()
    print('Offline authority review reproduced',sha256(data).hexdigest())
