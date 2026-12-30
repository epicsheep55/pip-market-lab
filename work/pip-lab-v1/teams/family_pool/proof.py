"""Final read-through of every published table and the principal evidence links."""
import hashlib
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish import ROOT, PROOF, MATCH, build, load, verify, write

def canonical(value, sign=False):
    if value is None:
        return '—'
    s = '-' if value < 0 else '+' if sign and value > 0 else ''
    return (s+f'{abs(value)//1000000}.{abs(value)%1000000:06}').replace('-','−')

def verify_report():
    rows, stats = build()
    hashes = load(ROOT/'Receipt.json',PROOF)['hashes']
    fixed = load(ROOT/'Fixed.json',hashes['Fixed.json'])
    ov = load(ROOT/'Overlap.json',hashes['Overlap.json'])
    agreement = load(ROOT/'review'/'Agreement.json',MATCH)
    verify(sum(r['scalars'] for r in agreement['bound']['match'].values()) == 225062)
    verify((ROOT/'Repeat-1.txt').read_bytes() == (ROOT/'Score-1.txt').read_bytes())
    verify(load(ROOT/'Breakdown.json','4e1bfe15cfbac2b32fb38a9737db6d6b5ef5870c3e0b9c8aa8fce714cb0a4083')['accounts'] == stats)
    verify(hashlib.sha256((ROOT/'Summary.csv').read_bytes()).hexdigest() ==
           '1cf2d2c2624aa433b6b3eda7b03166bb80f33e14a05cdc514c6d3fba0dd4484d')
    linked = []
    for file in (ROOT/'README.md', ROOT/'Schema.md', ROOT/'Plan.md', ROOT/'review'/'Review.md',
                 ROOT/'critic'/'Critique.md'):
        for link in re.findall(r'\]\(([^)]+)\)',file.read_text(encoding='utf-8')):
            dst = (file.parent/link).resolve()
            verify(dst.is_relative_to(ROOT.parents[1]) and dst.is_file())
            linked.append(dst)
    text = (ROOT/'README.md').read_text(encoding='utf-8')
    lines = [[v.strip() for v in row.split('|')[1:-1]] for row in text.splitlines()
             if row.startswith(('| Broad ', '| Solana '))]
    verify(len(lines) == 24)
    order = sorted(rows,key=lambda r:(r['rate']=='higher',r['group'],r['period']=='later',r['policy']))
    for i,r in enumerate(order):
        key = '|'.join(r[k] for k in ('group','period','rate','policy'))
        head = ('Broad' if r['group']=='majors' else 'Solana')+' '+r['period']
        policy = r['policy'].title()+('¹' if head == 'Solana validation' and r['policy']=='raw' else '')
        value = canonical(r['net']) if r['net'] is not None else 'Unresolved'
        common = [head,policy,str(r['sold'])]
        if i < 8:
            prices = [canonical(r['closed_gross'],True),canonical(r['closed_cost'])] if r['net'] is not None else ['—','—']
            expected = common+[str(r['wins']),str(r['stops'])]+prices+[value,canonical(r['without_best']),canonical(r['sol'])]
            if r['policy']=='family':
                j = i//2
                s = stats[key]['support']
                raw = stats[key.replace('|family','|raw')]['support']
                novel = ov[key.rsplit('|',1)[0]]['family']
                net = novel['new_relative_to_union']['net']
                verify(lines[16+j] == [head,str(r['bought']),str(novel['common']['starts']),str(r['absent']),
                       str(novel['fresh_time']),str(novel['new_relative_to_both']),canonical(net) if net is not None else 'Withheld'])
                verify(lines[20+j] == [head,str(r['reviews']),' / '.join(map(str,s['review_ties'][:3])),
                       str(s['distinct_winners_without_consensus']),f"{s['agreement_uses_tie']} of {r['orders']}",
                       str(s['ordered_support']['TA']),f"{raw['review_ties'][3]} ({raw['order_ties'][3]})"])
        else:
            exact = fixed[key.replace('|higher','')]
            outcome = (exact['reason'].title()+' after '+str(exact['sales'])) if exact['reason'] else canonical(exact['net'])
            expected = common+[value,canonical(r['sol']),outcome]
        verify(expected == lines[i])
    files = ['README.md','Receipt.json','Seal.json','publish.py','proof.py','Breakdown.json','Summary.csv',
             'review/Review.md','review/Agreement.json','review/Overlap-check.json','review/Postscore.json',
             'critic/Proof-3.json','critic/Critique.md','Score-1.txt','Repeat-1.txt']
    return dict(links=len(linked),tables=4,checked_rows=len(lines),counterfactuals=sum(r['rate']=='higher' for r in rows),
                sha256={fn:hashlib.sha256((ROOT/fn).read_bytes()).hexdigest() for fn in files})

if __name__ == '__main__':
    proof = verify_report()
    print('Proof.json',write('Proof.json',(json.dumps(proof,indent=2,sort_keys=True)+'\n').encode()))
    print('Table rows',proof['checked_rows'],'links',proof['links'])
