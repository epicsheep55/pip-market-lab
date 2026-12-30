"""Only artificial, offline UI data. Nothing in this file goes to outputs."""
from export import *
from unittest.mock import patch
import unittest
def fake(n=64,sparse=False,missing_entry=False,empty=False):
    right=START+n*SPAN
    from test_bench import market
    c={k:market()for k in NAMES}
    for ix,t in enumerate(range(START,END,S)):
        c[NAMES[0]][t]=(100,120,89,115,10000)
        c[NAMES[2]][t]=(100,103,64,89,5656)
    if sparse:
        # Keep the default trade open until the gap. Stress still stops on bar one.
        c['Freenet'][START+S]=(100,120,100,115,10000)
        del c['Freenet'][START+2*S]
    if missing_entry:del c['Freenet'][START+S]
    if empty:c={k:{} for k in NAMES}
    def features(q,t):
        return {k:{'why':'eligible' if close_history(v,t) else 'missing'} for k,v in q.items()}
    def history_gaps(items):
        return sum(y['why']=='missing' for x in items for y in x['features'].values())
    rows=[]
    for i in range(n):
        opts=[None]*6 if empty else [NAMES[0],NAMES[2],None,NAMES[i%4],NAMES[1],None]
        t=START+i*SPAN
        rows.append(dict(at=t,pick=dict(zip(ORDER,opts)),features=features(c,t)))
    with patch('forward.ci',return_value=[-1.,2.]):
        ledgers=[ledger(c,rows,s,stress,opened)for opened in [False,True]for s in ORDER for stress in [False,True]]
        for r in ledgers:r['lead']=False
    val=dict(rows=rows,ledgers=ledgers,missing=history_gaps(rows),until=right,
             sources={k+s:dict(status='unavailable') if empty else dict(status='ok',when=STOPS[k]+90)
                      for k in STOPS if STOPS[k]<=right for s in NAMES})
    major={k:market()for k in MAJORS}
    b={'groups':{}}
    for name,q in [('launch',c),('established',major)]:
        using=[dict(at=x['at'],features=features(q,x['at']),pick={k:(MAJORS[i%3] if v and name=='established' else v)for k,v in x['pick'].items()})for i,x in enumerate(rows)]
        if name=='established':b['decisions']=using
        b['groups'][name]=dict(missing=history_gaps(using),rules=[isolated(q,using,name)for name in ORDER],
                         passive={k:passive(z,right)for k,z in q.items()})
    times={k+'-'+s+'.json':STOPS[k]+120 for k in STOPS for s in MAJORS}
    val['coverage']=coverage(val,b,c,major,times)
    sample=[Reading('a','q',t,t,10+t/3600,3,True,True,False,i)for i,t in enumerate([1,950])]
    bits=process(sample,0,1200)
    bits['input_status']={}
    return val,b,[(None,bits) for _ in range(n//32)]

def write_fixtures():
    root=ROOT/'testonly'
    check(root.resolve()==root)
    root.mkdir(exist_ok=True)
    for sparse in (False,True):
        record=files(*fake(sparse=sparse))
        fn=root/('sparse.html' if sparse else 'standard.html')
        check(fn.resolve()==fn)
        fn.write_text(record['Forward.html'].replace('<body>','<body><strong>ARTIFICIAL TEST DATA ONLY</strong>'),encoding='utf8')

class OutputTests(unittest.TestCase):
    def test_csv_and_html(self):
        for n in (32,64):
            for sparse in (True,False):
                a=fake(n,sparse)
                record=files(*a)
                self.assertEqual(len(record['Results.csv'].splitlines()),25)
                self.assertEqual(len(record['Comparison.csv'].splitlines()),20)
                self.assertNotIn('http://',record['Forward.html'].replace('http://www.w3.org/2000/svg',''))
                self.assertNotIn('https://', record['Forward.html'])
                self.assertIn('Closed',record['Forward.html'])
                self.assertEqual(record['Forward.html'].count('id="model"'),1)
                self.assertEqual(record['Forward.html'].count('id="compareRows"'),1)
                self.assertEqual(len(record['Coverage.csv'].splitlines()),1+7*n//32)
                self.assertEqual(record['Forward.html'].count('id="candleRows"'),1)
                self.assertIn('Coverage.csv',record['Forward.html'])
    def test_stops(self):
        info=opening_stop()
        self.assertIn('0.0663%',info['note'])
        for amount in ('0.8199992','0.6969993','0.6974635','0.6904585'):
            self.assertIn(amount,info['detail'])
        flat={t:(1,1,1,1,1800) for t in range(START+S,START+SPAN,S)}
        self.assertEqual(project(flat,START,723662,TOKEN+WRAP,False)['exit'],'time')
        self.assertEqual(project(flat,START,723662,TOKEN+WRAP,True)['end'],START+2*S)
        for low,outcome in ((.99934,'time'),(.99933,'stop')):
            flat[START+S]=(1,1,low,1,1800)
            self.assertEqual(project(flat,START,723662,TOKEN+WRAP,False)['exit'],outcome)
    def test_missing_cases(self):
        for args,leg in [({'missing_entry':True},'entry'),({'sparse':True},'exit')]:
            a=fake(**args)
            report=view_model(*a)
            self.assertEqual(report['rows'][0]['gap']['leg'],leg)
            if leg=='exit':self.assertIsNone(report['rows'][1]['gap'])
            self.assertEqual(report['hold']['Freenet']['missing'],1)
            self.assertEqual(report['slots']['Freenet']['periods'][0]['missing'],1)
            self.assertGreater(report['slots']['Freenet']['histories'],1)
            self.assertIn('incomplete',report['head'])
            rows=list(csv.DictReader(StringIO(files(*a)['Comparison.csv'])))
            chart=next(x for x in rows if x['Markets']=='launch' and x['Asset or strategy']=='Chart momentum')
            self.assertIn(leg,chart['Status'])
            self.assertTrue(chart['Missing bar UTC'])
            self.assertEqual(chart['Gross USD'],'')
    def test_no_exposure(self):
        a=fake(empty=True)
        report=view_model(*a)
        self.assertIn('No complete',report['head'])
        self.assertEqual(report['coverage'],'0 / 256')
        self.assertEqual(report['hold']['Freenet']['missing'],255)
        for x in report['comparison']:
            if x['i']==5:self.assertEqual(x['gross'],0)
            else:self.assertIsNone(x['gross'])
    def test_wins_and_diagnostic_coverage(self):
        d,b,blocks=fake()
        report=view_model(d,b,[(None,None),blocks[1]])
        self.assertIsNone(report['pair']['all']['Both']['medians'][0])
        self.assertIsNotNone(report['pair']['all']['Both']['medians'][1])
        self.assertIn('reference market screen',report['blockers'])
        self.assertEqual([x['expected'] for x in report['slots']['BTC']['periods']],[189,128])
        for x in report['comparison']:
            expected=b['groups'][x['tag']]['rules'][x['i']]
            self.assertEqual(x['wins'],expected['rising'])
            self.assertEqual(x['skipped'],expected['skipped'])
        rows=list(csv.DictReader(StringIO(files(d,b,blocks)['Comparison.csv'])))
        self.assertTrue(any(row['Positive raw exits'] and int(row['Positive raw exits'])>0 for row in rows))
    def test_late_capture_and_missing_close(self):
        d,b,_=fake()
        from test_bench import market
        pools={s:market() for s in NAMES}
        majors={s:market() for s in MAJORS}
        del majors['SOL'][END-S]
        b['groups']['established']['passive']['SOL']=passive(majors['SOL'],END)
        d['sources']['aJOB']['when']=END+1
        d['coverage']=coverage(d,b,pools,majors,{'a-SOL.json':END+60})
        report=view_model(d,b,[(None,None)]*2)
        self.assertFalse(report['pair']['all']['Both']['available'])
        self.assertTrue(report['slots']['JOB']['periods'][0]['late'])
        self.assertTrue(report['slots']['SOL']['periods'][0]['late'])
        self.assertFalse(report['slots']['SOL']['periods'][1]['terminal'])
        self.assertEqual(report['slots']['SOL']['histories'],0)
        self.assertEqual(report['hold']['SOL']['missing'],1)
        self.assertIsNone(report['hold']['SOL']['total'])
        self.assertIn('retrospective',report['evidence'])
    def test_unmodified_scoring_inputs(self):
        d,b,blocks=fake(sparse=True)
        scored=lambda:raw([{k:v for k,v in d.items() if k!='coverage'},b,blocks])
        before=scored()
        files(d,b,blocks)
        self.assertEqual(scored(),before)
        b['groups']['launch']['rules'][0]['rising']+=1
        with self.assertRaises(ValueError):view_model(d,b,blocks)
    def test_escape(self):
        model=page({'test':'</script><script>not valid</script>'})
        self.assertNotIn('<script>not valid',model)
        with self.assertRaises(ValueError):as_csv([['=x']])
    def test_mismatched_net_blocked(self):
        a,b,c=fake()
        a['ledgers'][0]['net']=55
        with self.assertRaises(ValueError):files(a,b,c)
if __name__=='__main__':
    if sys.argv[1:]==['--fixtures']:write_fixtures()
    else:unittest.main()
