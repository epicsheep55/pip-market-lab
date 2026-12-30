"""PIP-448. Read-only decision audit of sealed PIP-440 records. No price simulation."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
PINS={
    'relay128/ideas/Result.json':'9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974',
    'relay128/ideas/Agreement.json':'695ea17e93b18e7a034bd4ea28aa9576a4865d387b4545e98c291e35a98f4bd0',
    'relay128/evidence50/Result.json':'a62f2e192387419d3d08316502c3e0a7124d441d54c1fba8ebf489be712e25cd',
}
ROLES=[
    dict(id='evidence50',task='Order the decisions and withhold inferences when original case keys or evidence are missing.',file='verify.py'),
    dict(id='controls',task='Test which changes the observed feed combinations identify and separate thresholds from sensitivities.',file='controls/audit.py'),
    dict(id='critic',task='Falsify double attribution, hidden duplicate assignments and a mislabeled delayed control.',file='critic/audit.py')]
EXPECTED=set(product(('full','restart'),('kucoin','binance'),('0','200')))

def need(value,why):
    if not value:
        raise ValueError(why)

def pack(x):
    return (json.dumps(x,ensure_ascii=False,allow_nan=False,indent=2,sort_keys=True)+'\n').encode()

def sealed(source,digest):
    path=LAB/source
    need(path.is_relative_to(LAB) and path.resolve()==path,'path')
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==digest,source)
    return raw

def classify(result,agreement):
    """Condition inference on the original crossed denominator and the signed verdicts."""
    if any(obj.get('missing')!=0 or obj.get('unresolved')!=0 or
           obj.get('study')!='PIP-440' or obj.get('accepted_for_live_use') is not False
           for obj in (result,agreement)):
        return 'withhold'
    cases=result.get('case_results',[])
    original=[(a['window'],a['feed'],a['micro']) for a in cases]
    if set(original)!=EXPECTED or len(original)!=len(EXPECTED):
        return 'withhold'
    passed=sorted('|'.join(k) for k,row in zip(original,cases) if row['failures']==[])
    if any(sorted(obj.get('cases_passed',[]))!=passed or
           obj.get('passed') is not (len(passed)==len(EXPECTED)) for obj in (result,agreement)):
        return 'withhold'
    if any(result.get(k)!=agreement.get(k) for k in ('schedule','freeze','verified','hold_hours','entry_delay_hours')):
        return 'withhold'
    # Only the signed historical verdict is reported. It grants no downstream credit.
    return 'reject' if len(passed)!=len(EXPECTED) else 'refer_for_review'

def checked():
    need(sys.version_info[:2]==(3,12) and __debug__ and sys.flags.dont_write_bytecode
         and sys.flags.isolated and sys.flags.no_site,'Run Python 3.12 -B -I -S')
    result,agreement,existing=(json.loads(sealed(s,h)) for s,h in PINS.items())
    need(result['agreement']==PINS['relay128/ideas/Agreement.json'],'wrong agreement')
    need(classify(result,agreement)==result['decision']=='reject','historical verdict')
    need(result['fixed_24_improvements']==6 and result['improved_on_24h_everywhere'] is False,'separate claim')
    need(result['cases_passed']==agreement['cases_passed'] and len(result['cases_passed'])==4,'four passing cases')
    for row in result['case_results']:
        expected=[] if row['feed']=='kucoin' else (['above_daily','no_asset'] if row['window']=='full' else ['above_cash'])
        need(row['failures']==expected,'failure attribution')
    need(result['evidence_is_overlapping'] and result['historical'] and result['post_hoc_exploratory'],'scope')
    need(existing['score']==[[1,4],[0,1],[0,1],[0,100],[0,4],None] and
         existing['verified_trades']==result['new_market_evidence']==agreement['new_quote_pairs']==0,
         'no new observations')
    faults=['omitted fee','duplicated account','promotion by relabel','unsettled sale','missing price','different schedule']
    for i,name in enumerate(faults):
        a,b=deepcopy(result),deepcopy(agreement)
        data=a['case_results']
        if i==0: data.pop()
        if i==1: data[-1]=data[0]
        if i==2: next(row for row in data if row['failures'])['failures']=[]
        if i==3: b['unresolved']=1
        if i==4: a['missing']=1
        if i==5: b['schedule']='other'
        need(classify(a,b)=='withhold',name)
    for key in ('id','task','file'):
        need(len(set(x[key] for x in ROLES))==len(ROLES)==3,key)
    modules={}
    sources=dict(PINS)
    for row in ROLES[1:]:
        module=run_path(str(HERE/row['file']))
        for source,pin in module['SOURCES'].items():
            need(sources.setdefault(source,pin)==pin,source)
            sealed(source,pin)
        receipt=module['proof']()
        need(receipt['checks']>0 and all(receipt[k] for k in ['decision','disproof','next_test']),row['id'])
        modules[row['id']]=receipt
    need(modules['critic']['fresh_trades']==modules['controls']['claims']['fresh_sales']==0,'credit')
    decision=dict(
        task='PIP-448',prior='PIP-440',decision='retain_rejection',
        scope='Historical diagnosis only. The assignment check covers planned questions, not other teams’ output.',
        sequence=[
            'Retain both windows, both feeds and both charges. Withhold the comparison on any missing input, open debit, changed key or conflicting receipt.',
            'Apply the original all-account and full-window requirements before any later diagnostic. Preserve the separate failed claim of improvement in all eight cases.',
            'For each start and charge compare the same signed KuCoin minus Binance gap twice. Gross difference less cost difference and the sum of purchase-category differences must each reconcile independently. Do not add them. Withhold attribution if they disagree.',
            'Keep review-level choices, funded trades, stops, skipped opportunities, monthly summaries and the fixed-week omission separate. A skipped order has no observed proceeds.',
            'Keep the six existing scores unchanged. For a claim about a single feed effect, require evidence varying one source while holding the other and study terms fixed.'
        ],
        passed_cases=4,cases=8,missing=0,unresolved=0,failures={'full_binance':['daily','strongest coin'],
          'restart_binance':['cash']},fixed_24_improvements=6,
        existing_score=existing['score'],next_action=existing['next_action'],
        fresh_sales=0,credit_added=0,live_authority=False,
        rejected_lead_mutations=faults,reviews=modules,inputs=sources,
        proof_hashes={x['file']:sha256((HERE/x['file']).read_bytes()).hexdigest() for x in ROLES})
    return {'Owners.json':pack(ROLES),'Result.json':pack(decision)}

if __name__=='__main__':
    need(len(sys.argv)==1,'No external inputs')
    for name,raw in checked().items():
        need((HERE/name).read_bytes()==raw,'receipt changed '+name)
        print(name,sha256(raw).hexdigest())
