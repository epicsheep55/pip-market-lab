"""Operator check for the reopening, deposit and shared-fee research."""
from pathlib import Path
import json,hashlib,sys
HERE=Path(__file__).resolve().parent
T=HERE.parents[1]/'teams'
def read(f,h):
    assert f.resolve()==f and f.is_relative_to(T)
    b=f.read_bytes()
    assert hashlib.sha256(b).hexdigest()==h
    return json.loads(b)if f.suffix=='.json'else b
def check(d,items):
    for k,h in items.items():read(d/k,h)
    return len(items)
def main():
    assert sys.version_info[:2]==(3,12)and __debug__
    d=T/'resumption'
    h=read(d/'handoff.json','30ce52331159cb1a97af182f012324bd32e149f530f666a3c05870f620478351')
    assert h['repeat_hashes_match']and check(d,h['files'])==27
    q=read(d/'review/receipt.json','ef53629ec4dbff40172a87753fb273726ef88d1b732b4adb2b341c31609cbf80')
    assert sum(q['events'].values())==q['checked']['events.csv']==42009 and q['events']['writeoff']==553 and q['checked']['cases.csv']==928
    d=T/'refund_test'
    body=read(d/'SHA256SUMS','a2a0fa9fba5d5ad8b2234ff692998ff3e0c2eea4a678f08445abcb7518b3a638')
    tab={k:v for v,k in (line.split('  ',1)for line in body.decode().splitlines())}
    assert check(d,tab)==25
    refund=read(d/'audit.json',tab['audit.json'])
    assert refund['overlapping_value_checks']==87 and refund['closure_implementation']is False
    d=T/'fee_frontier'
    x=read(d/'Reconciliation.json','6f19ce9c7307751fd9cb555bb384f81569b7b5fd094db369b5db9a9128a1f149')['sealed']
    control=read(d/'Receipt.json',x['lead'])['sealed']
    assert check(d,control['files'])==6
    info=read(d/'Summary.json',control['files']['Summary.json'])
    y=read(d/'review/Comparison.json','8bdfd80b3fbc4d4c70df9b8a06a1b3c7a087e52406c7041419139ae6081114db')
    assert y['all_match']and y['case_checks']['accounts']==info['counts']['accounts']==2496
    assert info['counts']['sale_rows']==273263 and info['eligible_for_execution']is False
    out=x['post_score_checks']
    assert out['full_cases']==104 and out['positive']==16 and out['maximum_late']==-111098
    assert out['positive_survive_best_month']==out['positive_survive_all_omissions']==out['positive_in_later_half']==0
    print('checked',q['checked']['cases.csv'],refund['overlapping_value_checks'],info['counts']['accounts'],out['full_cases'])
if __name__=='__main__':main()
