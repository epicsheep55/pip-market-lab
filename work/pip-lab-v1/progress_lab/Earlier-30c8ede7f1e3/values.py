"""Local evidence only. The net values in the page use millionths of a dollar."""
import csv, io, json
from decimal import Decimal
from hashlib import sha256

def require(ok,where):
    if not ok:raise ValueError(where)
def calculate(fetch):
    def proof(key,expected,kind='json'):
        b=fetch("teams/"+key)
        require(sha256(b).hexdigest()==expected,key)
        if kind=='csv':return list(csv.DictReader(io.StringIO(b.decode("utf-8-sig"))))
        return json.loads(b)
    snapshot=proof('double_check/Results.json','add4b0f817d1f8ae6e8ff50c8958c22665516e23faa89ee9e2bd410b0e652679')
    old=proof('week_reference/Tracks.csv','726c7a9f0c818e331e69d2a9978756088a30b3e2a09a1701768a290ad76c1090','csv')
    changes=proof('growing_book/Accounts.json','c738de9a139465876cc8ae98718096b43ea1ee3855d2c227d040f915760312c7')
    tests={}
    names={'growth':'Monthly selection'}
    for row in old:
        code=row['id']
        require(names.setdefault(code,row['rule'])==row['rule'],'name')
        k='|'.join(row[f]for f in ('group','id','period'))
        a=snapshot[k]
        require(int(row['original_sales'])==a['n'] and int(row['original_canceled'])==a['canceled'],'inventory')
        require((int(row['original_unresolved'])>0)==(a['end'] is None),'unresolved')
        if a['end'] is not None:
            require(8000000+Decimal(row['original_net_usd'])*1000000==a['end'],'price')
        require(8000000+Decimal(row['sol_net_usd'])*1000000==a['hold_sol'],'benchmark')
        require(k not in tests,'duplicate calendar')
        tests[k]=a
    require(len(tests)==48 and len(names)==13,'original')
    for v in changes:
        if (v['cost'],v['policy'],v['sizing'])!=('standard','Monthly','Growth'):continue
        k=v['group']+'|growth|'+v['phase']
        a=snapshot[k]
        require(k not in tests and v['sales']==a['n'] and v['final']==a['end'] and v['peak']==a['peak'],'monthly')
        require(a['hold_sol']==tests[k.replace('|growth|','|1|')]['hold_sol'],'same comparator')
        tests[k]=a
    require(len(tests)==len(snapshot)==52 and all(a['doubled'] is None and a['peak']>=8000000 for a in tests.values()),'sample')
    require(sum(a['end'] is None for a in tests.values())==5 and sum(a['canceled'] for a in tests.values())==2,'missing')
    require(max(a['peak']for a in tests.values())==8961333,'highest')
    for v in tests.values():
        require(v['end'] is None or v['end']<=v['peak'],'endpoint')
        require(v['peak_time']%3600==0 and v['hold_sol']>0,'time')
    short=proof('early_pressure/Summary.json','1165793e50b0de8bd99658f95166d43be434964738c948a4f3c8e2edf859b373')
    case=short['by_cost']['75']['coverage']
    q=case['eligible']
    require((q['n'],q['double']['witnessed'],q['double']['unknown'])==(660,4,186),'short')
    for rule in ('pressure','activity'):
        require(case[rule]['n']==12 and case[rule]['double']['witnessed']==0,'ranking')
    later=proof('later_growth/Accounts.json','d1350ad262728802266d9f0e4a925483223e45c568d80e8f9ba437f0435a4cc2')
    g,=[v for v in later if (v['cost'],v['policy'],v['sizing'])==('standard','Monthly','Growth')]
    require(g['final']==8012698 and g['sales']==21 and g['without_best']==-231496,'later selection')
    ref=proof('progress_review/Reference.json','2949aa88e26febbe221e35cb60b21d8d71fc5effbb4c7b767f4885a18c5e3a63')
    require(len(ref['tickets'])==39 and len(ref['net_whole_account_daily'])==5,'reference')
    monthly=proof('scale_question/Monthly.json','1bf6634e2c832e91fde248e1f1adc138be5a24d764b5ac5fd263780ad3c2b171')
    extra=proof('later_prices/Results.json','a51ad4e0bd77e2e4d11e3499d9983f06027eb005c34bb2eed3a3de15d67e11c2')
    receipt=proof('progress_review/Scale.json','17b0cdd7700d0e8b3927e2128cb7a86e0b51c0b0d2de0d08d063abf1e309ca44')
    records={}
    for fee in ('standard','lower','higher'):
        rows=sorted([m for m in monthly if m['case']=='scaled' and m['rate']==fee],key=lambda v:v['month'])
        plus=extra['scaled|'+fee]
        require(len(rows)==12 and len(plus['monthly'])==4,'calendar')
        series=[rows[:6],rows[6:],plus['monthly']]
        names_seen=[]
        blocks=[]
        for index,data in enumerate(series):
            base=40000000000
            block=[]
            for r in data:
                require(r['opening']==base and r['end']==base+r['net']==r['cash_end']+r['open_cost'],'cash')
                require(r['rate']==fee and r['case']=='scaled','fee')
                base=r['end']
                names_seen.append(r['month'])
                block.append(dict(month=r['month'],net=r['net'],sales=r['n']))
            require(sum(r['sales']for r in block)==[124,124,83][index],'sales')
            refblock=receipt['rates'][fee]['blocks'][index]
            require(refblock['start']==40000000000 and refblock['stake']==3100000000,'size')
            require([{k:v[k]for k in ('month','net','sales')}for v in refblock['months']]==block,'independent tally')
            blocks.append(block)
        require(names_seen==[f'{2025+(i+7)//12}-{(i+7)%12+1:02d}'for i in range(16)],'order')
        records[fee]=blocks
    return dict(tests=tests,names=names,scaled=records)
