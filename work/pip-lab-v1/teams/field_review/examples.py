"""Only explicitly pinned, synthetic materials are loaded by this module."""
from copy import deepcopy
import sys
from common import check, eq

# Each pair is the first published mock, then the revision with 20-hour holds.
SYNTHETIC='ce9663d5c6b7f6971269b99bcafd78cea4c07482aae0d99240c456b7c3adfe1e'
CASES={
    'partial':('missed','lost',
        'bad1ba50c5e0d4a7610a75bed4ac84113f8ebf0898f13b04d589f111035abb31',
        'ac34c933d03116dfd07e3947377b5dc7e4530562480dee29568567cba48f3fa5'),
    'whole':('mixed','complete',
        'c2d17f951c33f5f6b110bbadada6a58f07d1199461233497466b49eb4e08d403',
        '9ff4f5c4c5322a3e23632372b2a06bc0a3ed34ca66af924b25774fccc704193b'),
    'none':('no_pairs','empty',
        'b42c2fcdcd78a689e98d548ad54ecd30cf8660c3e79fbe1f4dc1ae604a251c90',
        '3feb801cd36376f09ca67e447a734cffbad4227b4bec4e8eb8d223c9b2cb37f4'),
    'split':('peer','absent',
        'd3c6f9a119d62db358a3654e34d60a9490937f3c43349c145547001f510d5a91',
        '343ee5104032e3794ee3efd05ea57a8bce5ea07de306315c24ef650fe3e49be2'),
    'idle':('funding','idle',
        'e1c87430bbc3e7c64ca909f8e546f9d412924750673aaba370beb46da702a49f',
        'b5e1035532e1d6ab05192733edc4227e0db944c74ba9d95ca3b03117944b5c77')
}

CURRENT={
    'partial':'ecb443d4bca9b45817f3587a65f9721aaea144c8dbf71d7eaaef639a8cafcd5f',
    'whole':'8b8075625d16721b296252051bdb99ceae3b4dff0586a92fda819797b81c329b',
    'none':'63c23f7dafc9916dc00d0d4273a8bede979bf4561cb289070774efb6b287494b',
    'split':'38f7cac9d5d36e6e6ba44b611d33cc1003e7c76a0bd98d15620102280f83a149',
    'idle':'2f56ed3ed071f03db1031a0c69f3d7a34373a0c3e65638bc4e8aa8c180d158cb'
}

def independent(log):
    import reader
    states=['observed' if x else 'missing' for x in log]
    return dict(complete_calendar=True,pins=['x' if x else 'missing' for x in log],
        coverage=reader.inventory(log,states),
        results=reader.calculate(log,states,list(map(reader.pick,log))))

def rejected(func):
    try:
        func()
    except ValueError:
        return True
    raise AssertionError('deliberate corruption accepted')

def invented_catalog(a,mock,name):
    """A separate toy market to exercise cases absent from the archived HTML."""
    from common import CLOCKS
    h=dict(slots=CLOCKS,visits=[],schedule='synthetic',head='synthetic',halted=None)
    for i,slot in enumerate(CLOCKS):
        if name=='halt' and i>5:
            h['visits'].append(None)
            continue
        ready=not (name=='halt' and i==5)
        if not ready:
            h['halted']='synthetic-stop'
        rows=[]
        for k in (1,2,3,4,5,6,7,101):
            if i==4 and ((name=='unselected' and k==1) or (name=='passive' and k==101)):
                continue
            renamed=name=='identity' and i>=4 and k==101
            eligible=not ((name=='passive' and i and k==101) or (name=='extra' and k<=100))
            value=100+i*(k%3-1)
            if name=='reserve' and k==101 and i>=4:
                value*=1000
            rows.append(dict(id=str(k),symbol='X'+str(k),slug='different' if renamed else 'toy-'+str(k),
                 rank=k,active=True,price=str(value),h='1' if eligible else '0',d='1',w='1',
                 volume=str(20_000_000+k),cap='200000000',page=k//100))
        h['visits'].append(dict(rows=rows,slot=slot,status='complete' if ready else 'unknown',
            screen=mock.model.screen(rows,ready),begin=0,finish=30000,pages=[dict(sync=0 if ready else None)],
            attempted=1,halted=h['halted']))
    market=mock.outcome.analyze(h,12)
    books=mock.accounts.study(h)
    perfect={'evidence':mock.calc.evaluate(h,market)}
    c=a.catalog.reconstruct(market,True)
    accounts=a.carry.reconstruct(books,market)
    ceiling=a.hindsight.reconstruct(perfect,market)
    eq(c,mock.s.broad(market),'new synthetic catalog')
    eq(accounts,mock.s.carry(books),'new synthetic holdings')
    eq(ceiling,mock.s.ceiling(perfect),'new synthetic hindsight')
    wide=accounts['broad_50']
    result=(c['screens']['core']['count'],ceiling['50']['count'],ceiling['50']['active'],
            wide['carry']['state'],wide['hold']['state'],wide['matched']['state'])
    eq(result,{
      'unselected':(11,10,10,'complete','complete','complete'),
      'identity':(10,10,10,'changed','changed','changed'),
      'passive':(11,11,11,'complete','missing','complete'),
      'extra':(11,11,0,'complete','complete','complete'),
      'reserve':(11,11,11,'complete','complete','shortfall'),
      'halt':(4,4,4,'unknown','unknown','unknown')}[name],'predeclared toy outcomes')
    return result

def challenge(a,expected):
    tests=[]
    primary=['route','branches',a.routes.PRIMARY]
    def spoil(example,key,new):
        old=expected[example]
        needle=deepcopy(old)
        target=needle
        for part in key[:-1]:
            target=target[part]
        target[key[-1]]=new(target[key[-1]]) if callable(new) else new
        tests.append(rejected(lambda:eq(needle,old,'altered fixture')))
    spoil('none',primary+['matched','total'],0)
    spoil('partial',primary+['matched','first'],lambda v:-v)
    spoil('partial',primary+['versus','total'],lambda v:v//3)
    spoil('split',primary+['valid','n'],lambda v:v-1)
    spoil('whole',primary+['wsol','total'],lambda v:v+1)
    spoil('whole',primary+['wait','total'],lambda v:v*100)
    spoil('whole',primary+['points',0,'i'],True)
    spoil('idle',primary+['path','ending'],8_000_000)
    spoil('whole',['route','holds','minimum.minimum.standard','JUP'],lambda v:v*1000)
    spoil('whole',['route','setup',1,'locked'],lambda v:v-1)
    spoil('whole',['catalog','screens','core','diff','50','amount'],lambda v:-v)
    spoil('whole',['catalog','screens','liquid','diff','20','better'],lambda v:v+1)
    spoil('none',['catalog','screens','broad','total','50'],0)
    spoil('idle',['catalog','screens','broad','total','50'],None)
    spoil('whole',['carry','broad_20','matched_delta'],lambda v:-v)
    spoil('whole',['carry','core_50','reset','fees'],lambda v:v+1)
    spoil('whole',['carry','liquid_50','renewals'],lambda v:v+1)
    spoil('whole',['ceiling','20','perfect'],lambda v:-v)
    spoil('whole',['ceiling','50','wider'],lambda v:v+1)
    spoil('partial',['ceiling','50','count'],11)
    return sum(tests)

def run(a):
    sys.path[:0]=[str(a.FIELD),str(a.TEAM/'new_route_review')]
    import mock
    logs=a.read(a.TEAM/'new_route_review'/'Synthetic-inputs.json',SYNTHETIC)
    extras={n:invented_catalog(a,mock,n) for n in
            ('unselected','identity','passive','extra','reserve','halt')}
    for name,log in logs.items():
        expect=a.routes.reconstruct(independent(log),True)
        eq(mock.s.routes(mock.quote.evaluate(log,True)[0]),expect,'toy routes '+name)
    reports=[]
    expected={}
    for name,(scenario,market,original,revised) in CASES.items():
        trade=independent(logs[scenario])
        study=mock.catalog(market)
        for stamp in (original,revised,CURRENT[name]):
            file=a.FIELD/('Draft-'+stamp[:12]+'.html')
            eq(a.destination('preview',stamp,str(file)),file,'exact draft name')
            rejected(lambda:a.destination('preview',stamp,str(a.FIELD/'Draft-000000000000.html')))
            rejected(lambda:a.destination('final',stamp,str(file)))
            eq(a.destination('final',stamp),a.PUBLIC/'Fieldwork.html','released name')
            body=a.read(file,stamp,False)
            parsed=a.page(body,True,stamp==original)
            rejected(lambda:a.page(body,False))
            wanted=a.calculate(trade,*study,True,name,stamp==original)
            eq(parsed,wanted,'draft')
            reports.append(a.report(parsed,stamp))
            if stamp==CURRENT[name]:
                check(b'function magnitude(v,places)' in body,'tiny amount display missing')
                expected[name]=wanted
        if name=='whole':
            full=study
            whole_body=body
    count=challenge(a,expected)
    # Also challenge source consistency before the output comparison.
    market,books,perfect=full
    market['pairs']['0040-0240']['broad']['legs'][0]['net50']='0.000000'
    rejected(lambda:a.catalog.reconstruct(market,True))
    market,books,perfect=mock.catalog('complete')
    books['summary']['broad']['50']['reset']['turnover']='0.000000'
    rejected(lambda:a.carry.reconstruct(books,market))
    perfect['evidence']['common_complete']['50']['breadth']['forced']['same_count']='-1.000000'
    rejected(lambda:a.hindsight.reconstruct(perfect,market))
    rejected(lambda:a.page(whole_body.replace(b'vs.total/3',b'vs.total/9'),True))
    rejected(lambda:a.page(whole_body,False))
    # Update the policy hash as well, so that a unit or sign bug is caught by the UI checks.
    import base64,hashlib
    def corrupt(old,new):
        def digest(text):
            script=text.split('<script>')[1].split('</script>')[0].encode('utf8')
            return base64.b64encode(hashlib.sha256(script).digest()).decode()
        raw=whole_body.decode('utf8').replace('\r\n','\n')
        altered=raw.replace(old,new,1)
        check(altered!=raw,'mutation trigger')
        rewritten=altered.replace(digest(raw),digest(altered)).encode('utf8')
        rejected(lambda:a.page(rewritten,True))
    for before,after in [('Math.abs(n)/1e4','Math.abs(n)/1e6'),('n<0?"−"','n<0?"+"'),
                         ('vs.total/3','vs.total/9'),('balance-8000000-v','balance-8000000+v'),
                         ('0.62¢','62¢'),('v<.5*10**(-places)','v<0')]:
        corrupt(before,after)
    return dict(test='synthetic only',receipts=reports,extra_catalogs=extras,
                synthetic_routes=sorted(logs),altered_displays_rejected=count,
                altered_sources_rejected=3,html_challenges_rejected=8)

