"""Check all 16-month hits in the initial receipt against saved monthly changes."""
import csv
import hashlib
import json
from decimal import Decimal as D
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / 'pulse33' / 'robustness'


def verify(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def money(x):
    return format(x,'.2f')


def run():
    verify(sys.version_info[:2] == (3,12), 'Python 3.12')
    receipt = HERE/'Initial.json'
    verify(sha(receipt)=='2b061f2b887ce38c91dc7f8de695f87771bad6fa974ec5db028f136f69c9ac1a','receipt')
    initial = json.loads(receipt.read_text(encoding='utf-8-sig'))
    for label in ['Months.csv','Result.json']:
        verify(sha(ROOT/label)==initial['inputs_sha256']['robustness/'+label], label)
    verify(sha(ROOT/'Plan.md')=='4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023','fee assumptions')
    publication = json.loads((ROOT/'Result.json').read_text())
    selected = [k for k,v in initial['cases'].items() if v['passed']['m16']]
    verify(len(selected)==4,'four paths expected')
    with (ROOT/'Months.csv').open(newline='',encoding='utf-8-sig') as source:
        all_rows = list(csv.DictReader(source))
    results = {}
    for key in selected:
        market,span,cost,rule = key.split('.')
        verify(market=='crypto' and span=='Long','unexpected market')
        rows = [r for r in all_rows if (r['span'],r['cost'],r['strategy'],D(r['budget_usd']))==
                (span,cost,rule,D(40000))]
        verify(len(rows)==83 and rows[15]['month']=='2021-04' and rows[27]['month']=='2022-04','calendar')
        rate = D(publication['cost_bps_per_side'][cost])/10000
        values = [D(40000)]
        for r in rows:
            values.append(values[-1]+D(r['change_usd']))
            verify(abs(values[-1]-D(r['liquidation_usd']))<D('0.000001'),'cumulative valuation')
        m16 = rows[15]
        cash, opens = D(m16['cash_usd']),int(m16['open_positions'])
        net_mark = values[16]-cash
        verify((opens==0 and net_mark==0) or (opens==3 and net_mark>0),'cash/open mismatch')
        gross = net_mark/(1-rate)
        miss = next((i for i,x in enumerate(values) if i>16 and x<40000+4000*i),None)
        verify(miss is not None,'unexpected unbroken run')
        results[key] = {
            'm16_net_value':money(values[16]),'cash':money(cash),'cash_reaches_104000':cash>=104000,
            'open_positions':opens,'net_mark':money(net_mark),'implied_gross_open_mark':money(gross),
            'implied_fee_on_open_positions':money(gross-net_mark),'cost_bps_per_side':str(rate*10000),
            'following_12_change':money(values[28]-values[16]),'m16_to_end':money(values[-1]-values[16]),
            'm16_to_end_mean':money((values[-1]-values[16])/67),'end':money(values[-1]),
            'first_subsequent_miss':{'month':rows[miss-1]['month'],'number':miss,'value':money(values[miss]),
                                     'target':40000+4000*miss},
            'terminal_open_positions':int(rows[-1]['open_positions']),
            'after_m16_months_on_or_above_target':sum(x>=40000+i*4000 for i,x in enumerate(values) if i>16)}
    return {'records':results,'script_sha256':sha(Path(__file__)),'scope_sha256':sha(HERE/'Followup.md'),
            'initial_sha256':sha(receipt),'protocol_sha256':sha(ROOT/'Plan.md'),
            'limitation':'Implied fees only on open marks. Monthly totals do not identify individual prices.'}


if __name__=='__main__':
    print(json.dumps(run(),indent=2,sort_keys=True))
