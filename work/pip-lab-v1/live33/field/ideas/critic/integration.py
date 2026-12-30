"""Read-only integration. Synthetic comparison arguments only."""
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PINS={
    '../compare.py':'20f2319cf3137c7da4b6c29f7a0d58129e60dba1f6a81a27b09efed59e9f75d9',
    'audit.py':'48646aae531d8ed0f92624eaf6bc826ca0cb8cf7db0119650e8d3ac418648cca',
    'witnesses.py':'7946bd386be32475ef51f1f46f261f5cdbe98898e277a3c22582432998a9ad8a',
    'Witnesses.json':'e7a57fdb4dedc03aed38882456910bdf754c1bf848059f2db1b4e869bca5502b',
}


def render():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    for name,pin in PINS.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    assert runpy.run_path(str(HERE/'witnesses.py'))['render']()==(HERE/'Witnesses.json').read_bytes()
    compare=runpy.run_path(str(HERE.parent/'compare.py'))['compare']
    audit=runpy.run_path(str(HERE/'audit.py'))['audit']
    checked=audit(compare)
    mutations={}
    for field in ('fixed','cheap','dear'):
        def altered(*args):
            data=compare(*args)
            # Change just one strictness rule. Preserve the fixed-mode priority.
            if field=='fixed' and data['fixed']==0:
                data['outcome']=('both_caps_short' if data['cheap']<0 else
                                 'mixed' if data['dear']<0 else 'robust_difference')
            if field=='cheap' and data['fixed']<0 and data['cheap']==0:
                data['outcome']='both_caps_short'
            if field=='dear' and data['fixed']<0 and data['dear']==0:
                data['outcome']='mixed'
            return data
        try:
            audit(altered)
        except AssertionError as err:
            reason,args,correct,wrong=err.args[0]
            assert reason=='outcome' and correct!=wrong and compare(*args)[field]==0
            mutations[field]=dict(input=[str(x) for x in args],expected=correct,rejected=wrong)
        else:
            raise AssertionError('undetected mutation '+field)
    doc=dict(pins=PINS,verifier=sha256(Path(__file__).read_bytes()).hexdigest(),
             agreement=checked,zero_mutations=mutations,failures=[])
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


def verify():
    """Recompute the full receipt and return its verified comparison summary."""
    raw=render()
    assert (HERE/'Agreement.json').read_bytes()==raw
    return json.loads(raw)['agreement']


if __name__=='__main__':
    print('Synthetic integration verified',verify())
