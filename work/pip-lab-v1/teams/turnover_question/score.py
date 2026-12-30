"""Run only the fixed PIP-184 sealed paths. Existing files must match exactly."""
import hashlib,json,runpy,sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
SEAL='726150cffd3fb23b4659a8cbd92e76597d5ba1f523f5bea3fe1bafca94c9ccff'


def sealed():
    def load(name,pin):
        p=HERE/name
        if p.resolve(strict=True)!=p or not p.is_file(): raise ValueError('unexpected path')
        blob=p.read_bytes()
        if hashlib.sha256(blob).hexdigest()!=pin:raise ValueError('pin: '+name)
        return blob
    pre=json.loads(load('Seal.json',SEAL))['preflight']
    for name,pin in pre.items():load(name,pin)
    return runpy.run_path(str(HERE/'replay.py'))


def main():
    r=sealed()
    paths,coverage,grid,mutation=r['all_paths'](True,True)
    baseline=r['baseline'](paths,coverage,grid)
    r['check'](r['encode'](baseline)==(HERE/'Baseline.json').read_bytes(), 'baseline changed')
    r['check'](grid==(HERE/'Rankings.jsonl').read_bytes(), 'decision grid changed')
    r['check'](len(paths)==16,'design')
    raw=r['encode'](dict(seal=SEAL,paths=paths,mutation=mutation))
    print('Results.json',r['immutable']('Results.json',raw))
    print('Mutations',sum(v['all_decision_and_later_bars_replaced'] for v in mutation.values()))
    print('key n net closed_net gross fees vetoes stops without_best SOL unsettled')
    for k,v in paths.items():
        print(k,v['n'],v['net'],v['closed_net'],v['gross'],v['fees'],v['vetoes'],v['audit'].get('stop',0),v['without_best'],v['hold_sol'],v['unresolved'])


if __name__=='__main__':
    main()

