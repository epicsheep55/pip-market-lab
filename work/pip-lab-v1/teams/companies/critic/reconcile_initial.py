"""Read-only comparison against two independent company extractions after the original digest."""
import csv, io, json, sys
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import check as c
seal="0ce7ffbd6dc2c0a7cf216a801ba568fdcc240620c828d67df3652036071d0c75"
lab=here.parent
def readpin():
    x=(here/'Independent.json').read_bytes()
    assert c.sha(x)==seal
    j=json.loads(x)
    for k,v in j['input_digests'].items():
        assert c.sha((here/k).read_bytes())==v
    assert c.run()==j['records']
    return {(r['symbol'],r['FY']):r for r in j['records']}
def verify_series():
    scored=readpin()
    rows=c.inputrows()
    fields=dict(revenue='revenue',operating_income='operating',net_income='net',cfo='operations_cash',
                capex='invested_cash',sbc='compensation',diluted_shares='diluted_as_filed')
    checks={}
    def same(category,x,y):
        assert type(x)==type(y) and x==y,(category,x,y)
        checks[category]=checks.get(category,0)+1
    def compare(r,x,multiple=1,role='annual'):
        for field,key in fields.items():
            same(role+'_'+field,x[field]*(multiple if field=='diluted_shares' else 1),
                 c.shares(r) if field=='diluted_shares' else r[key])
    files={}
    for sym,path in [('GOOGL','alphabet/Facts.json'),('NVDA','nvidia/Facts.json')]:
        raw=(lab/path).read_bytes()
        files[path]=c.sha(raw)
        data=json.loads(raw)
        same('ticker',data.get('ticker',data.get('listing')),sym)
        ys=data['years']
        assert len(ys)==4
        assert [y['year'] for y in ys]==[year for ticker,year in rows if ticker==sym]
        for x in ys:
            y=x['year']
            r=rows[sym,y]
            for xk,rk in [('end','fiscal_end'),('filed','filed'),('source','filing'),('index' if sym=='NVDA' else 'filing_detail','index')]:
                same('source_'+rk,x[xk],r[rk])
            compare(r,x)
            if sym=='NVDA':
                same('as_filed_units',x['diluted_shares_as_filed'],r['diluted_as_filed'])
                same('split_factor',x['split_factor_to_common'],r['split_multiplier'])
            else:
                same('converted_A_plus_C',x['diluted_class_a_as_converted']+x['diluted_class_c'],c.shares(r))
        if sym=='NVDA':
            assert len(data['as_filed_pairs'])==3
            for year,pair in zip([2024,2025,2026],data['as_filed_pairs'],strict=True):
                assert pair['year']==year
                now=rows[sym,year]
                same('paired_source',pair['source'],now['filing'])
                same('pair_multiplier',pair['common_basis_factor'],now['split_multiplier'])
                for role,y in [('current',year),('previous',year-1)]:
                    same('pair_year',pair[role]['year'],y)
                    compare(rows[sym,y],pair[role],now['split_multiplier'],'pair_'+role)
        else:
            labels=data['prior_column_fields']
            assert len(labels)==7 and set(labels)==set(fields)
            for y in [2023,2024,2025]:
                prev=data['as_filed_previous_year_by_10k'][str(y)]
                compare(rows[sym,y-1],dict(zip(labels,prev,strict=True)),1,'pair_previous')
    return {'original_digest':seal,'inputs':files,'script':c.sha(Path(__file__).read_bytes()),
            'matches':checks,'total_matches':sum(checks.values()),'original_rows':len(scored),'mismatches':0}
def save(name,receipt):
    data=c.serialize(receipt)
    out=here/name
    assert sys.argv[1:] in (['save'],['check'])
    if sys.argv[1]=='save':
        with out.open('xb')as f:f.write(data)
    assert out.read_bytes()==data
    print(name,receipt.get('total_matches'),c.sha(data))
if __name__=='__main__':
    save('Sources.json',verify_series())
