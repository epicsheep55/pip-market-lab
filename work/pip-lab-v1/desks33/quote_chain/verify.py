"""Read-only verification from any working directory. Python 3.12 -B -I -S."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys

BASE = Path(__file__).resolve().parent
PINS = {
    'Plan.md':'f67d5436d19bc9a937721e015bdf36fc09a952d5e1bcd9a085ddc5c857a95fa1',
    'Owners.json':'e77d42473e51d788c17867b9c628af27d4e4179a82996ec1cbb624212503c295',
    'before-origin.py.txt':'01ad68a75b5d6a661224a08342c5dbe1c89793dc7578aff95b91c546e0ef9a34',
    'before-life-limit.py.txt':'2e67b3400f66e61d6699150c36449a810b5492bc72aa6ff5213349a69e83c1f4',
    'chain.py':'9d63bf069b499a351a4860d94c5548c8e13db018ca054b24893fa5a700f7597b',
    'study.py':'2c86523daea0fe9186a89baa01df71fe16cf39f222678c42f99e0d665e398da0',
    'examples.py':'0c4346d25cf1d7e47678a07c6343dbfdd8627281fde57484445bc1a7a21d4ac4',
    'stop_gap/historical.py':'139ccf7c56a25dcec4e8a93c360a80a5247a33daf23cdebd6f525f22bc77b1dd',
    'critic/check.py':'5bece5d2623d59adf29147ee3e90adfde615d7c47d5297d0b956f0b99367f7b5',
    'Result.json':'5d7fa7643a1c26d18533e519f4de9ae47012b5f34ec0a9af88b61639fece59b4'
}


def local(event, args):
    if event.startswith(('socket.', 'subprocess.', 'urllib.', 'http.client.', 'os.spawn',
                         'os.exec', 'os.system', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir')):
        raise PermissionError(event)
    if event == 'open' and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND):
        raise PermissionError('writes disabled')


def verify():
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise RuntimeError('Use Python 3.12 with assertions enabled')
    for file, digest in PINS.items():
        assert sha256((BASE/file).read_bytes()).hexdigest() == digest, file
    owners = json.loads((BASE/'Owners.json').read_bytes())
    assert len(owners)==3 and {o['id'] for o in owners}=={'execution','stop_gap','critic'}
    assert len({o['file'] for o in owners})==3 and all(o['file'] in PINS and o['task'] for o in owners)
    packet = runpy.run_path(str(BASE/'study.py'))['result']()
    payload = (json.dumps(packet,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('utf-8')
    assert payload == (BASE/'Result.json').read_bytes()
    real, synthetic, separate = (packet[k] for k in ('observed','synthetic','independent'))
    assert real['promoted']==real['verified_trades']==real['coverage']['verified_pairs']==0
    assert len(real['checked'])==3 and all(r['chain']=='unknown' for r in real['checked'])
    assert synthetic['adversarial_within_boundary']==25 and synthetic['observed_credit']==0
    for case in synthetic['checks'].values():
        assert case['research_only'] and not (case['approval'] or case['live_authority'] or case['verified_trades'])
        assert case['intersection']!='supported' or case['prior']==case['chain']=='supported'
    assert separate['previous_supported_hybrid'] and separate['earlier_prefix_false_supports']==5
    assert separate['revised_checks']==88 and separate['controls']['mix']==15
    assert separate['mixed_supported']==separate['promoted_priors']==separate['approvals']==0
    return {'observed_refusals':len(real['checked']), 'observed_promotions':0,
            'synthetic_withheld':25,'synthetic_controls':len(synthetic['controls']),
            'custody_counterexample':1,'independent_checks':separate['revised_checks'],
            'mixed_supported':0,'authority':False,'research_only':True}


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.addaudithook(local)
    print(json.dumps(verify(),sort_keys=True))
