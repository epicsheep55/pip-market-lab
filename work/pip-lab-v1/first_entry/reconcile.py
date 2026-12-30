"""Third check of the public methods. Synthetic values only. No app imports."""
from pathlib import Path
import hashlib,sys,json,csv,math,itertools
from fractions import Fraction as F
from collections import Counter
HERE=Path(__file__).resolve().parent
TEAMS=HERE.parent/'teams'
def check(q):
    if not q:raise ValueError('mismatch')
def checked(name,pin):
    f=TEAMS/name
    check(f==f.resolve()and f.is_relative_to(TEAMS)and f.is_file())
    data=f.read_bytes()
    check(hashlib.sha256(data).hexdigest()==pin)
    return data
def source():
    route='38b948d7b38575850bf42ae1c07cd9c3f4bdf8d1c2f0899e2f639ad9d7485873'
    z=json.loads(checked('first_route/Receipt.json',route))
    check(z['abstract_balance_cases']==36 and z['same_start_extra_storage_cases']==12
          and z['same_start_extra_storage_passes']==0 and z['different_start_extra_storage_passes']==3)
    for name,pin in z['evidence_sha256'].items():checked('first_route/'+name,pin)
    scope='22f996fc004c4bbfed72d4b7e28eab16876e7f3e5cde31f46d2b75d554bb12d3'
    o=json.loads(checked('sol_evidence_scope/Matrix.json',scope))
    check(o['counts']['distinct_net_pairs']==169 and o['counts']['distinct_gross_worlds']==1534)
    check(o['counts']['categories']['cancel']==12)
    roles='7fdf19a1b4e587ef74e0afdabc6f2b0a97b9f89f8c62a645dc87eefd8f9d7ca3'
    checked('sol_evidence_scope/Roles.json',roles)
    plan='46df843cce50df59a4d21a00b865031b91565d6e12bababf12ee7f79688114c9'
    manifest=checked('setup_thresholds/SHA256.txt',plan).decode().splitlines()
    for line in manifest:
        pin,path=line.split(None,1);checked('setup_thresholds/'+path,pin)
    grid='b391784a887061d609eff2cbd674594e8a8cea7fdbcfdbbd9e63a5b6208fbb66'
    rows=list(csv.DictReader(checked('setup_thresholds/Grid.csv',grid).decode().splitlines()))
    check(len(rows)==648)
    return rows,dict(routes=route,balances=scope,attribution=roles,setup=plan,grid=grid)
def case(row):
    sol,w,extra,proposal=(int(row[k])for k in ('sol','target_bytes','tracker_bytes','proposal_micro'))
    acc=row['new_accounts']
    mode=row['size_mode']
    # Work in microdollars with rational costs. Derive both margins separately.
    rent=lambda width:F(sol*2575*(width+128),1000)
    gas=F(50*sol)
    target=rent(w)
    bridge=rent(165)
    supplement=rent(extra)if extra else 0
    deposits=target*int(acc in ('target','both'))+bridge*int(acc in ('bridge','both'))+supplement
    allowance=math.ceil(gas/100)*100
    check(int(row['public_return_min_micro'])==math.ceil(F(19,20)*proposal+2*allowance))
    room=820000-gas
    temporary=room-sol*5000
    spend=temporary
    if proposal>temporary and mode!='provisional_control':
        spend=room-target-bridge-supplement*int(mode=='fully_accounted')
    p=math.floor(min(proposal,spend))
    check(p==int(row['selected_micro']))
    bill=p+deposits+gas
    worst=F(85,100)*bill+gas
    floor=F(95,100)*p+2*gas
    check(math.ceil(floor)==int(row['return95_micro'])and (math.floor(worst)+1)==int(row['return_stop_micro']))
    why=[]
    if bill>820000:why.append('cap')
    if p*F(97,100)<=worst:why.append('mark')
    expected='+'.join(why)or'possible'
    check(row['financial']==expected)
    if mode=='copied_size':check(row['copied_policy']==('unmodeled_SOL'if supplement else expected))
    highest=math.floor(min(proposal,room-deposits))
    def possible(q):
        return (420000<=q<=proposal and q+gas+deposits<=820000
                and F(95,100)*q<=q-2*gas and F(85,100)*(q+deposits+gas)<F(97,100)*q-gas)
    ceiling='impossible'if not possible(highest)else'room' if highest==proposal else'smaller'
    check(row['any_size']==ceiling)
    check((expected=='possible')==possible(p))
    if expected=='possible' and mode=='copied_size' and not extra:
        # Price bands alone guarantee a mark only when even the low end passes.
        test='safe_band' if F(97,103)*p>worst else 'needs_lot'
    else:test=None
    return (sol,w,extra,proposal,acc,mode),test,ceiling!='impossible'and expected!='possible'
def run():
    rows,digests=source()
    population=set(itertools.product((45,60,75),(165,170),(0,90,160),(420000,620000,820000),
        ('none','target','bridge','both'),('copied_size','fully_accounted','provisional_control')))
    counts=Counter();bands=Counter();conflicts=Counter()
    for row in rows:
        key,band,disagree=case(row)
        check(key in population)
        population.remove(key)
        if key[4]=='bridge':continue
        if band:bands[band]+=1
        if disagree:conflicts[str(key[2])+'_'+key[5]]+=1
        if key[5]=='copied_size':
            counts['all']+=1
            if row['copied_policy']=='unmodeled_SOL':counts['unexplained_tracker']+=1
            elif row['copied_policy']=='possible':
                counts['fresh_smaller'if row['changed']=='1' else 'same_amount']+=1
            else:counts['no_room']+=1
    check(not population)
    check(counts==dict(all=162,unexplained_tracker=108,fresh_smaller=16,same_amount=24,no_room=14))
    check(bands==dict(safe_band=34,needs_lot=6))
    check(conflicts['160_fully_accounted']==2 and conflicts['90_copied_size']==2)
    return dict(scope='synthetic only',pins=digests,rows=len(rows),selection=counts,bands=bands,
                favorable_limit_but_size_impossible=conflicts,method=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12)and sys.argv[1:]in ([],['record']))
    o=run()
    b=(json.dumps(o,sort_keys=True,indent=2)+'\n').encode()
    p=HERE/'Checked.json'
    if sys.argv[1:]:
        with p.open('xb')as out:out.write(b)
    check(p.read_bytes()==b)
    print(o['selection'],o['bands'],hashlib.sha256(b).hexdigest())
