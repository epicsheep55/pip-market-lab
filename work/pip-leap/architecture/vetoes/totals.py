"""Independent arithmetic checks on aggregate counts. No market or wallet connection."""
from pathlib import Path
from hashlib import sha256
import json,csv,io
EXPECTED='b0149a309c26f41a2c7f7b3373d2ae7254127236e09991c92f525f4a77aaa099'
PLAN='442e120d9060c4cfe1583d381a4ae3d71e5ec0d0356d7cccd411a9b8f14b6df9'
TEAMS={'RUG_GUARD','MACRO_CHIEF','MIGRATION','X_SENTIMENT','TG_SCANNER','DEV_WATCHER',
       'LIQUIDITY_WARDEN','WHALE_TRACKER','VOLUME_ANALYST'}
COMBOS=('both_passed','macro_no','rug_no','both_no')
FIELDS={'base','roles','risk','cross','rug','issues','single','macro','posture','alerts','deferred'}
def need(value,note):
    if not value:raise ValueError(note)
def proof(x):
    need(set(x)==FIELDS,'totals schema')
    need(set(x['roles'])<=TEAMS and set(x['risk'])<=set(COMBOS),'ballot labels')
    def n(table,k):return x[table].get(k,{}).get('checks',0)
    def total(t):return sum(v['checks']for v in x[t].values())
    all_rows=n('base','reviews')
    kinds=x['base'].get('reviews',{}).get('mints',0)
    for table,details in x.items():
        for code,v in details.items():
            need(type(code)is str and len(code)<=30 and code.replace('_','').isalnum(),'code')
            need(set(v)=={'checks','mints'}and type(v['checks'])is type(v['mints'])is int,'integer totals')
            need(1<=v['mints']<=min(v['checks'],kinds)and v['checks']<=all_rows,'count or mint total')
    need(total('cross')==total('risk')==all_rows,'reviews')
    matrix=[[n('cross',str(i)+'_'+name) for name in COMBOS]for i in range(10)]
    for j,t in enumerate(COMBOS):
        need(sum(row[j] for row in matrix)==n('risk',t),'column')
    for i,row in enumerate(matrix):
        for j,yes in enumerate((2,1,1,0)):
            if i<yes or i>7+yes:need(row[j]==0,'impossible risk votes')
    need(sum(i*sum(row)for i,row in enumerate(matrix))==total('roles'),'yes count')
    need(sum(sum(row)for row in matrix[7:])==n('base','seven'),'seven ceiling')
    need(sum(row[0]for row in matrix[7:])==n('base','seven_risk_clear'),'both yes')
    for tag,role in [('rug','RUG_GUARD'),('macro','MACRO_CHIEF')]:
        need(total(tag)==n('base',tag+'_no')==n('risk','both_no')+n('risk',tag+'_no')==all_rows-n('roles',role),tag)
    checked=total('rug')-n('rug','unresolved')
    need(total('issues')>=2*checked-total('single') and checked>=total('single'),'multi reason')
    for k in x['single']:
        need(n('issues',k)>=n('single',k),'included')
    need(n('base','deferred')==total('deferred')==n('macro','deferred')+n('base','deferred_other'),'deferred')
    need(n('deferred','deferred')==n('macro','deferred'),'deferred stage')
    need(n('base','stated_both')<=min(n('macro','deferred'),n('risk','both_no'),n('base','deferred_rug_no')),'both deferral')
    for xk,sk in [('trend',('market_limit','market_data')),('unresolved',('unresolved',))]:
        need(n('posture',xk)==sum(n('macro',k) for k in sk),'market posture')
    need(total('posture')==total('macro'),'market veto count')
    return all_rows
def table(data):
    stream=io.StringIO()
    w=csv.writer(stream,lineterminator='\n')
    w.writerow(['block','group','metric','reviews','distinct_mints'])
    for block in data:
        for name,items in sorted(block['counts'].items()):
            for label,value in sorted(items.items()):
                w.writerow([block['block'],name,label,value['checks'],value['mints']])
    return stream.getvalue().encode()
def check():
    loc=Path(__file__).resolve().parent
    for row in (loc/'SHA256SUMS.txt').read_text(encoding='utf8').splitlines():
        h,k=row.split('  ',1)
        f=loc/k
        need(f.resolve()==f and f.parent==loc and sha256(f.read_bytes()).hexdigest()==h,'file')
    need(sha256((loc/'Code.json').read_bytes()).hexdigest()==EXPECTED,'code pin')
    need(sha256((loc/'Plan.json').read_bytes()).hexdigest()==PLAN,'method pin')
    doc=json.loads((loc/'Counts.json').read_bytes())
    need([r['block']for r in doc]in (['a'],['a','b']),'labels')
    for b in doc:
        need(b['verified']==PLAN and b['code']==EXPECTED,'study')
        print(b['block'],proof(b['counts']),'verified review totals')
    need(table(doc)==(loc/'Counts.csv').read_bytes(),'export')

if __name__=='__main__':check()
