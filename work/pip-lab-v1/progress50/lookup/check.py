"""Resolve every stored pointer and compare renamed inputs. No sale or quote is simulated here."""
from pathlib import Path
import sys
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
import index as i
from index import HERE,c,P,csv,json,io
SHA='f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044'
def validate(index):
    assert i.counts()==index and len(index['registry'])==98
    ids={}
    seen=set()
    references={}
    for item in index['registry']:
        p,name=item['period'],item['label']
        assert (p,name)not in ids
        ids[p,name]=item
        for exit_rule in i.RULES:
            for cost,file in item[exit_rule].items():
                if file not in references:
                    references[file]=list(csv.DictReader(io.StringIO((P/file).read_text('ascii')),strict=True))
                choices=[]
                for n,row in enumerate(references[file]):
                    if row['micro']!=cost:continue
                    if file=='Accounts.csv':
                        if row['span']!='all':continue
                        period='later'
                    else:
                        period=row['period']
                        if period=='full':period='later'
                    if 'omitted'in row:
                        if file.startswith('leaveout/'):label='without/'+row['omitted'].lower()+'/'+row['rule']
                        else:label='blocked/'+row['omitted'].lower().replace('+','_')
                    else:label=row.get('strategy',row.get('rule','plurality'))
                    if p==period and name==label:
                        i.physical(row)
                        if 'missing'in row:assert row['missing']=='0'
                        assert file.startswith('continuation/')==(exit_rule=='continuation')
                        choices.append((n,row['cash']))
                assert len(choices)==1,(item,file,cost)
                identity=file,choices[0][0]
                assert identity not in seen
                seen.add(identity)
    assert len(seen)==284
    return dict(rows=len(seen),paths=len(references),scopes=len({r['scope']for r in ids.values()}))
def encode(period,lists):
    dates=c.TIMES[period]
    text='rule,decision_utc,symbol\n'
    for task,seq in lists.items():
        text+=''.join('%s,%s,%s\n'%(task,t,seq.get(j,''))for j,t in enumerate(dates))
    return text.encode('ascii')
def demo():
    out=[]
    for period in c.TIMES:
        stock=c.build(period)
        one=dict(stock['picks']['plurality'])
        second=dict(one)
        second.pop(min(second))
        offered=[encode(period,{'a_first':one,'b_alternate':second}),encode(period,{'c_renamed':one})]
        for rule in i.RULES:
            result=i.check(period,'all',200,rule,offered)
            assert list(result)==['a_first','b_alternate','c_renamed']
            first,near,renamed=result.values()
            assert first['exact']==['plurality'] and near['exact']==[] and renamed['exact']==['plurality']
            assert renamed['keeper']=='a_first' and near['keeper']is None
            assert len({v['review_group']for v in result.values()})==1
            assert not near['references'] and not renamed['references']
            cash=None
            if rule=='new':assert not first['references'] and not first['recorded']
            else:
                path='support/Accounts.csv'if rule=='daily'else 'continuation/Accounts.csv'
                assert first['references']==[path] and first['recorded']==['plurality']
                cash,=[r['cash']for r in csv.DictReader((P/path).open()) if r['period']==period and
                     r.get('strategy','plurality')=='plurality'and r['micro']=='200']
            out.append(dict(period=period,rule=rule,cash=cash,proposals=result))
        assert D(out[-2]['cash'])!=D(out[-3]['cash'])
    return out
def report(save):
    data=(HERE/'Catalog.json').read_bytes()
    assert c.digest(data)==SHA
    evidence=dict(catalog=SHA,program=c.digest((HERE/'check.py').read_bytes()),proof=validate(json.loads(data)),examples=demo())
    file=HERE/'Linked.json'
    raw=(json.dumps(evidence,indent=2,sort_keys=True)+'\n').encode()
    if save:
        with file.open('xb')as f:f.write(raw)
    assert file.read_bytes()==raw
    print(c.digest(raw),evidence['proof'],[(q['period'],q['rule'],q['cash'])for q in evidence['examples']])
if __name__=='__main__':
    op,=sys.argv[1:]
    assert op in ('save','verify')
    report(op=='save')
