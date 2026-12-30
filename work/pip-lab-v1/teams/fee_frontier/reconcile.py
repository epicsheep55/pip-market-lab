"""Post-score accounting check of stored event rows, all decision summaries, and reviewer alignment."""
from collections import Counter,defaultdict
import csv,gzip,hashlib,json,sys
from datetime import datetime,UTC
from seal import HOME,NAMES,RATES,PERIODS,SETUP,signature,check,locked

KEY=('group','window','setup','bp','flat','sale_bp','omitted')

def index(r):
    return tuple(r[k] for k in KEY)

def read(name):
    return json.loads((HOME/name).read_bytes())

def table(name):
    with (HOME/name).open('r',encoding='ascii',newline='') as f:
        rows=list(csv.DictReader(f))
    out={index(r):r for r in rows}
    check(len(rows)==len(out),'duplicate row')
    return out

def verify_orders(cases):
    details={}
    active=None
    overlap=defaultdict(set)
    repeats=Counter()
    with gzip.open(HOME/'Sales.csv.gz','rt',encoding='ascii',newline='') as f:
        for r in csv.DictReader(f):
            key=index(r)
            if active!=key:
                check(key not in details,'case appeared twice')
                info=dict(sales=0,cash=8000000,peak=8000000,draw=0,deposit=0,raw=0,friction=0,paid=0,received=0,
                          reduced=0,minimum_stake=620000,extensions=0,stops=0)
                details[key]=info
                info['hash']=hashlib.sha256()
                active=key
                prior=0
                used=set()
            symbol=r['symbol']
            now,buy,end,size,prev,open_pay,payout,raw,fees,setup,net,cash,renew=(
                int(r[k]) for k in ('decision','entry','exit','stake','prior_cash','paid','received','raw',
                                    'friction','deposit','net','cash','extensions'))
            rate=int(r['flat'])
            check(prior<now and now%21600==0 and now+3600==buy<=end,'sale order')
            check(symbol!=r['omitted'] and symbol in NAMES[r['group']],'excluded symbol')
            check(cash==prev+net and prev==info['cash'] and open_pay==size+rate,'debited principal')
            check(setup==(SETUP[r['setup']] if symbol not in used else 0),'repeated account lock')
            check(size==10000*min(62,(min(820000,prev//10)-setup-2*rate)//10000) and size>=420000,'cap')
            check(raw-fees-setup==net==payout-open_pay-setup and fees>=2*rate,'recovery')
            info['peak']=max(info['peak'],cash)
            info['draw']=max(info['draw'],info['peak']-cash)
            info['minimum_stake']=min(info['minimum_stake'],size)
            info['cash']=cash
            info['sales']+=1
            info['reduced']+=size<620000
            info['stops']+=r['reason']=='stop'
            for attr in ['deposit','raw','friction','paid','received','extensions']: info[attr]+=int(r[attr])
            info['hash'].update(f'{symbol},{buy},{end},{size},{net},{cash}\n'.encode('ascii'))
            prior=end
            used.add(symbol)
            if not r['omitted'] and r['bp']=='5' and rate==310 and r['setup']=='existing':
                overlap[r['group'],r['window']].add((symbol,buy,end))
            repeats[r['group'],symbol,buy,end]+=1
    check(details.keys()==cases.keys(),'ledger coverage')
    for k,v in details.items():
        v['sale_digest']=v.pop('hash').hexdigest()
        check(v.pop('peak')>=8000000,'settled peak')
        v['net']=v['cash']-8000000
        v['trade_net']=v['net']+v['deposit']
        for field,n in v.items():
            check(cases[k][field]==str(n),f'{k} stored {field}')
    same={}
    for g in NAMES:
        f=overlap[g,'full']
        y=overlap[g,'early']|overlap[g,'late']
        same[g]=dict(full=len(f),reset_sales=len(y),intersection=len(f&y),distinct_intervals=len(f|y))
    return dict(total_rows=sum(repeats.values()),distinct_group_symbol_entry_exit=len(repeats),
                peak_repetitions=max(repeats.values()),strongest_two_component_overlap=same)

def check_primary(cases,primary):
    check(len(cases)==2496 and len(primary)==312,'scope')
    for key,v in primary.items():
        record=cases[key]
        check(not key[-1] and all(v[k]==val for k,val in record.items()),'primary copy')
        net=int(v['net'])
        omitted=[(int(cases[key[:-1]+(s,)]['net']),s) for s in NAMES[v['group']]]
        tests={'test_cash':net>0,'test_btc':net>int(v['hold_btc']),'test_first':net>int(v['hold_first']),
               'test_sale':int(v['without_sale'])>0,'test_month':int(v['without_month'])>0,
               'test_asset':int(v['without_asset'])>0,'test_reranked':min(omitted)[0]>0}
        check(all(v[k]==str(a) for k,a in tests.items()),'primary test')
        expected=all(tests.values()) and (int(v['sales'])>=100 or v['window']!='full')
        check(str(expected)==v['conditions_met'],'primary gate')
        check(min(omitted)==(int(v['worst_exclusion_net']),v['worst_exclusion']),'worst case')
        check(int(v['positive_exclusions'])==sum(q>0 for q,s in omitted),'positive exclusions')
    full=[r for r in primary.values() if r['window']=='full']
    positive=[r for r in full if int(r['net'])>0]
    late=[int(r['net']) for r in primary.values() if r['window']=='late']
    return dict(full_cases=len(full),positive=len(positive),positive_two_nonzero_charges=sum(int(x['bp'])>0 and int(x['flat'])>0 for x in positive),
                positive_survive_best_month=sum(x['test_month']=='True' for x in positive),
                positive_survive_all_omissions=sum(x['test_reranked']=='True' for x in positive),
                positive_in_later_half=sum(z>0 for z in late),maximum_late=max(late),
                too_small_skips=sum(int(r['too_small']) for r in cases.values()),
                accounts_with_skips=sum(int(r['too_small'])>0 for r in cases.values()))

def run():
    receipt=read('Receipt.json')['sealed']
    check(receipt['code']==signature(HOME/'Code.json'),'run identity')
    for name,h in receipt['files'].items(): check(signature(HOME/name)==h,name)
    critic=read('review/Comparison.json')
    check(critic['critic']==signature(HOME/'review/Independent.json'),'critic identity')
    for name,h in critic['lead_files'].items(): check(receipt['files'][name]==h,'critic reviewed different file')
    cases=table('Cases.csv')
    primary=table('Primary.csv')
    evidence=verify_orders(cases)
    evidence.update(check_primary(cases,primary))
    check(critic['case_checks']['accounts']==len(cases) and critic['case_checks']['sale_rows']==evidence['total_rows'],'coverage')
    return dict(script=signature(HOME/'reconcile.py'),lead=signature(HOME/'Receipt.json'),
                reviewer=signature(HOME/'review/Comparison.json'),post_score_checks=evidence)

if __name__=='__main__':
    check(sys.argv[1:] in (['record'],['verify']),'record or verify')
    result=run()
    print(locked('Reconciliation.json',result,sys.argv[1]=='record'),json.dumps(result,indent=2))
