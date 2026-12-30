"""Offline exercise of signed labels, missingness, exact arithmetic and release integrity."""
from fractions import Fraction as Q
import json
from hashlib import sha256
from delay_reference import compare,DUE
from test_delay_reference import vector
from delay_reconcile import reconcile

def encode(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),default=lambda n:float(n)).encode()

def transport(v):
    if type(v)is Q:return str(v)
    if type(v)is dict:return {k:transport(w)for k,w in v.items()}
    if type(v)is list:return list(map(transport,v))
    return v

def fixture():
    pin='a'*64
    inputs=vector()
    for i in [5,32]:
        del inputs[i]
    inputs[9]['rows']['ETH']=[]
    inputs[42]=dict(state='missing',cause='missed',index=42,scheduled=DUE[42],seal=pin,checked=DUE[42]+101)
    inputs[11]['rows']['JUP']=[]
    inputs[39]['rows']['BTC']*=2
    inputs[45]['rows']['BNB'][0]['min_order']=None
    source={f'{i:02d}.json':encode(s) for i,s in inputs.items()}
    digest={f'{i:02d}.json':None if i not in inputs else sha256(source[f'{i:02d}.json']).hexdigest() for i in range(48)}
    readings=[]
    for i in range(48):
        row=inputs.get(i)
        readings.append({'index':i,'scheduled':DUE[i],'state':row['state'] if row else 'missing',
            'cause':row.get('cause') if row else 'no_record',
            **{k:row.get(k)if row else None for k in ('as_of','started','received')}})
    data=compare(inputs)
    for label,values in data['rows'].items():
        for r in values:
            i=r['index']
            r.update(block=i//2,group=label,first=DUE[4*i],supported=r['status']=='paired',
                     errors=[]if r['status']!='missing'else[[r['which'],'all','gap']])
            row=lambda j,asset:inputs[4*i+j]['rows'][asset][0]
            if r['members'] is not None:
                twice=lambda j,asset:row(j,asset)['bid']+row(j,asset)['ask']
                r.update(scores={k:twice(1,k)/twice(0,k)-1 for k in r['members']})
            if r['chosen']:
                chosen=r['chosen']
                r.update(decision_pass=row(1,chosen)['passed'])
            if r['status'] in ('paired','single'):
                end=row(3,chosen)
                start=row(2,chosen)
                r.update(entry_yes=start['yes'],entry_pass=start['passed'],
                         entry=start['ask'],sale=end['bid'],entry_min=start['min_order'],sale_min=end['min_order'])
            for k,v in [('status','state'),('index','sequence'),('yes','decision_yes'),
                        ('midpoint','mid'),('waiting','delayed'),('members','eligible')]:
                if k in r:r[v]=r.pop(k)
    published=dict(files=digest,pin=pin,readings=readings,through=12,study=transport(data))
    return published,source

def run():
    doc,sources=fixture()
    def exercise():
        blob=encode(doc)
        return reconcile(12,doc['pin'],sources,blob,sha256(blob).hexdigest())
    healthy=exercise()
    assert healthy['common']==[0,3,4,5,6,7,11]
    for mode in ('changed','inserted','response','gap','weight','tag','score','entry','absence','reason','reorder','grant','clock'):
        doc,sources=fixture()
        if mode=='changed':sources['01.json']+=b' '
        elif mode=='inserted':sources['05.json']=b'{}'
        elif mode=='response':doc['study']['rows']['majors'][0]['chosen']='BTC'
        elif mode=='gap':doc['study']['joint'].append(2)
        elif mode=='weight':doc['study']['summary']['related']['primary']['gap']='1/71'
        elif mode=='tag':doc['study']['rows']['majors'][1]['supported']=True
        elif mode=='score':doc['study']['rows']['majors'][0]['scores']['ETH']='1/2'
        elif mode=='entry':doc['study']['rows']['majors'][0]['entry']='199/2'
        elif mode=='absence':doc['readings'][5]['started']=DUE[1]
        elif mode=='reason':doc['readings'][42]['cause']='no_record'
        elif mode=='reorder':doc['study']['rows']['related'][0]['block']=2
        elif mode=='grant':doc['study']['rows']['majors'][0]['decision_pass']=False
        else:doc['readings'][0]['as_of']+=1
        try:exercise()
        except ValueError:pass
        else:raise AssertionError(mode)
    return healthy['verified_fields']

if __name__=='__main__':print('synthetic release match',run(),'fields, 13 refusals')
