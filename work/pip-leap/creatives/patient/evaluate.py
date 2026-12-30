"""Independent, file-local replay of all frozen monthly accounts."""
from market import history,write,BASE,sha256
from model import *

def main():
    tape,report=history()
    for a,v in report.items():
        print(a,'hours',v['accepted'],'/',v['expected'],'files',len(v['files']),'gaps',len(v['gaps']),
               'archive errors',[f['name'] for f in v['files'] if 'error' in f],flush=True)
    cases=[]
    ledger=[]
    log=[]
    alternate=[]
    for interval in PERIODS:
        for rule in RULES:
            for panel in PANELS:
                s,tx,ds=model(tape,interval,rule,panel)
                cases.append(s)
                ledger.extend(tx)
                log.extend(ds)
                if s['renew_collisions']:alternate.append(model(tape,interval,rule,panel,False)[0])
                if s['account']=='continuous' or (s['rule']=='annual' and s['panel']=='primary'):
                    print(*[s[x] for x in ['account','rule','panel','status','buys','stops','forced','exposed_hours','missing_entry','contribution','pnl_timed','without_best','terminal_value']],flush=True)
    print('Total cases',len(cases),'sales',len(ledger),'decisions',len(log),'Collisions',len(alternate),
          'Unresolved',sum(r['status']=='unknown' for r in cases))
    assert len(cases)==210
    digests={}
    for filename,data in [('inputs.json',report),('accounts.csv',cases),('sales.csv',ledger),('decisions.csv',log),
                          ('nonrenewal-sensitivity.json',alternate)]:
        digests[filename]=write(filename,data)
    write('manifest.json',dict(outputs=digests,
        code={f:sha256((BASE/f).read_bytes()).hexdigest() for f in ['model.py','market.py','test_patient.py','evaluate.py']},
        units='USD at USDT parity except fields explicitly identified as lamports and micro dollars',
        counts=dict(accounts=len(cases),sales=len(ledger),decisions=len(log),unresolved=sum(r['status']=='unknown' for r in cases)),
        conventions=['Opening account prices at prior closes, flat sizing at actual 01 UTC fill open.',
         'Primary and higher use buy price multiplied by one plus allowance, sale multiplied by one minus allowance.',
         'Zero cost panel retains temporary deposit ceiling and no network debit.',
         'Adverse panel uses resale factor only and network fees. Optimistic has no temporary deposit.',
         '01 UTC target restoration after a 00 UTC stop. If relevant, nonrenewal sensitivity shown separately.',
         'Unknown required holding low or exit freezes an account. Hold has no low requirement.',
         'Stop when net proceeds at hourly low are at or below 85% of principal plus actual entry fee.',
         'Best positive sale removed from terminal-price-relative contribution without resizing.']))
if __name__=='__main__':main()
