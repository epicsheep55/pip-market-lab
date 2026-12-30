"""Cross-check the two receipts, reviewer fixtures and public reports."""
from pathlib import Path
from hashlib import sha256
import json,re,runpy

root=Path(__file__).resolve().parent
runner=runpy.run_path(str(root/'score.py'))
r=runner['sealed']()
check=r['check']


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def read(name):
    return json.loads((root/name).read_bytes())


def main():
    doc=read('Results.json')
    paths=doc['paths']
    effects=read('Effects.json')
    recheck=read('replica/Complete.json')
    proof=read('replica/Comparison.json')
    example=read('adverse/Matched02.json')
    check(sha(root/'Results.json')==proof['lead']==recheck['normalized_sha256']==effects['results']==
          'efc8768f59630d3b9ac92417afaa6346e10286ccbc131d907054b1ec13b1ddf9','digest')
    check(proof['all_match'] and recheck['complete_match'] and read('adverse/Matched01.json')==example,'independence')
    check(example['candidate']==sha(root/'replay.py') and example['probe']==sha(root/'adverse/probe.py'),'fixtures')
    check(sha(root/'replica/SHA256SUMS')=='9c8feb65b6883f35e19aa85e94c9296d2eb53da44d59f30fcb55094664382bb0','replica')
    for line in (root/'replica/SHA256SUMS').read_text().splitlines():
        pin,name=line.split('  ',1)
        check(sha(root/'replica'/name)==pin,'replica '+name)
    counts=recheck['counts']
    check(counts['sales']==sum(len(x['trades']) for x in paths.values())==effects['sales']==1708,'sales')
    check(counts['actions']==sum(len(x['actions']) for x in paths.values())==7068,'actions')
    check(counts['prefix_grids']==sum(z['all_decision_and_later_bars_replaced'] for z in doc['mutation'].values())==2920,'timing')
    check(all(not z['forbidden_reads'] and not z['changes'] for z in doc['mutation'].values()),'clairvoyance')
    check(effects['positive_pairs']==effects['completed_pairs']==6 and effects['positive_accounts']==0 and effects['unresolved']==4,'outcomes')
    unique=len({tuple(t[1:4]) for x in paths.values() for t in x['trades']})
    check(unique==676,'duplicate scenarios')
    files={}
    for p in sorted(root.rglob('*')):
        if not p.is_file() or p.name=='Receipt.json':continue
        check(p==p.resolve() and not p.is_symlink() and p.is_relative_to(root),'file location')
        key=p.relative_to(root).as_posix()
        files[key]=sha(p)
        if p.suffix=='.md':
            for loc in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
                if loc.startswith('https://'):continue
                path=(p.parent/loc.partition('#')[0]).resolve()
                check(path==(root/'Receipt.json') or (path.is_relative_to(root.parents[1]) and path.is_file()),'missing reference '+key+' '+loc)
    receipt={'seal':runner['SEAL'],'results':effects['results'],'files':files,
             'complete_pairs':6,'lower_loss_pairs':6,'positive_challenge_books':0,'unknown_books':4,
             'paths':len(paths),'distinct_market_intervals':unique,'repeated_sales':counts['sales'],
             'reviewer_match':True,'future_tests':2920,'synthetic_checks':sum(example['matched'].values()),
             'live_or_deployment_eligible':False,'new_data':False}
    print('Receipt.json',r['immutable']('Receipt.json',r['encode'](receipt)))
    print('README.md',files['README.md'],'Replica',files['replica/Review.md'])


if __name__=='__main__':
    main()
