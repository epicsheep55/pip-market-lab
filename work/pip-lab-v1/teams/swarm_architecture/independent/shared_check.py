"""Verify the optimized variant against the same predeclared out-of-band controls."""
from pathlib import Path
import json,sys,importlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from precision import *
def pin_harness(module_hash):
    hashes=pins('../one_pass.py','../SharedSeal.json','shared_check.py','ExtraSeal.json')
    assert hashes['../one_pass.py']==module_hash and hashes['ExtraSeal.json']=='31a26eb2d5fca6a6efa4ade474bf230a5a9f062995ada01cbc547b351bf8171e'
    assert json.loads((here.parent/'SharedSeal.json').read_bytes())['files']['one_pass.py']==module_hash
    for folder in ('Reserve-01.json','ReserveSeal.json','ExtraSeal.json'):
        doc=json.loads((here/folder).read_bytes())
        assert doc['sources']==pins(*doc['sources'])
    assert expected()==doc['expected']
    return hashes
def sources():
    for case,first in sealed():
        yield 'adversarial',case,ref(case,first) if first!='ValueError'else 'ValueError'
    for stage,case in extras():
        answer=ref(case)
        assert stage==answer[1]
        yield 'new',case,answer
    for mode,t,case,_,answer,n in longitudinal():yield mode,case,answer
    for case,_,answer in team_sets():yield 'shared',case,answer
def run(tag,pin):
    assert tag.isalnum()
    meta=pin_harness(pin)
    base=json.loads((here/'Reserve-01.json').read_bytes())
    assert base['logical']==505 and base['calls']==962 and base['mismatch']==0
    revised=importlib.import_module('one_pass')
    assert Path(revised.__file__).resolve()==here.parent/'one_pass.py'
    assert revised.Quote is primary.Quote and revised.Budget is primary.Budget and revised.Market is primary.Market
    scores=[]
    failures=[]
    def observe(label,c,reference):
        outputs=[]
        truth=stamp(binary(reference))
        for back in ((0,1) if reference!='ValueError' else (0,)):
            inputs=parameters(c)
            if back:
                inputs['quotes']=tuple(reversed(inputs['quotes']))
                for k in ('catalog','providers','last'):
                    if inputs[k] is not None:inputs[k]=dict(reversed(inputs[k].items()))
            before={k:v.copy()if type(v)in (list,dict) else v for k,v in inputs.items()}
            try:got=revised.reserve(**inputs)
            except ValueError:got='ValueError'
            assert inputs==before
            outputs.append(stamp(binary(got)))
            if outputs[-1]!=truth:
                failures.append(dict(label=label,case=c.tag,back=back,expected=reference,got=got))
            elif reference!='ValueError':strict(c,got[0])
        row=dict(label=label,name=c.tag,expected=truth,actual=outputs,
                 status=reference[1] if reference!='ValueError'else 'ValueError')
        scores.append(row)
        return row
    for known,(label,c,target)in zip(base['results'],sources(),strict=True):
        current=observe(label,c,target)
        assert current['expected']==known['expected'] and current['label']==known['label'] and known['name']==c.tag
        assert known['actual']==[known['expected']]*len(current['actual'])
    for c,pairs,stage in precision():
        ans=ref(c)
        assert ans[1]==stage and tuple(x['pair']for x in ans[0]['shortlist'])==pairs
        observe('precision',c,ans)
    assert meta==pin_harness(pin)
    doc=dict(sources=meta,logical=len(scores),calls=sum(len(r['actual'])for r in scores),mismatch=len(failures),
             disagreements=failures,cases=scores,repeat_digest=stamp(binary(scores[:505])),baseline_digest=stamp(binary(base['results'])))
    print('Shared',save(here/f'Shared-{tag}.json',doc),doc['logical'],doc['calls'],'mismatches',len(failures))
    assert not failures and doc['baseline_digest']==doc['repeat_digest']
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    run(*sys.argv[1:])
