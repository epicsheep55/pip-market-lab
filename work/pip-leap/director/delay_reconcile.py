"""Offline comparison for supply of explicitly released, sanitized delayed observations only."""
from fractions import Fraction as Q
from hashlib import sha256
from delay_reference import compare, valid, SETS, ASSERTED, DUE, TEAMS, exact, RISKS
import json

def fields(pairs):
    result={}
    for k,v in pairs:
        valid(k not in result,'duplicate key')
        result[k]=v
    return result

def reject(value):
    raise ValueError('unexpected numeric input')

def packet(raw,expected):
    valid(type(raw)is bytes and sha256(raw).hexdigest()==expected,'public data mismatch')
    return json.loads(raw.decode('utf-8-sig'),parse_constant=reject,parse_float=Q,object_pairs_hook=fields)

def reconcile(through,pin,archive,release,release_digest):
    """archive maps each packet filename to its approved original public bytes."""
    doc=packet(release,release_digest)
    valid(type(pin)is str and len(pin)==64 and set(pin)<=set('0123456789abcdef'),'invalid plan id')
    valid(type(doc['through']) is type(doc['study']['through']) is int,'invalid sequence type')
    valid(doc['pin']==pin and through==doc['through']==doc['study']['through'],'wrong plan')
    valid(type(through)is int and 1<=through<=12,'expected complete quartets')
    files=doc['files']
    valid(set(files)=={f'{i:02d}.json' for i in range(4*through)},'receipt coverage')
    valid(set(archive)=={k for k,v in files.items()if v is not None},'unreleased packet')
    observations={}
    headers=doc['readings']
    valid(type(headers)is list and len(headers)==4*through,'partial headers')
    for i,brief in enumerate(headers):
        valid(type(brief['index'])is type(brief['scheduled'])is int and brief['index']==i and brief['scheduled']==DUE[i],'bad chronology')
        filename=f'{i:02d}.json'
        if filename not in archive:
            valid(brief['state']=='missing' and brief.get('cause')=='no_record','missing file incorrectly described')
            valid(all(brief.get(k)is None for k in ('started','as_of','received')),'data with missing evidence')
            continue
        record=packet(archive[filename],files[filename])
        valid(type(record['index'])is type(record['scheduled'])is int and record['index']==i and record['seal']==pin and record['scheduled']==DUE[i],'packet identity')
        valid(exact(record['checked'])>=DUE[i],'check predates request')
        valid(brief['state']==record['state'] and record['state'] in ('missing','ready'),'disagreed status')
        if record['state']=='missing':
            valid('rows' not in record and type(record['cause'])is str and brief['cause']==record['cause'],'missing record evidence')
            valid(all(brief.get(k)is None for k in ('started','as_of','received')),'data with missing evidence')
        else:
            valid(brief.get('cause')is None and all(brief[k]==record[k] for k in ('as_of','started','received')),'release metadata differs')
            valid(set(record['rows'])==set(TEAMS),'packet membership')
        observations[i]=record
    result=compare(observations,through)
    public=doc['study']
    checked=0
    def match(local,reported):
        nonlocal checked
        if isinstance(local,dict):
            valid(isinstance(reported,dict) and set(local)==set(reported),'field disagreement')
            for key,value in local.items():match(value,reported[key])
        elif isinstance(local,list):
            valid(isinstance(reported,list) and len(local)==len(reported),'length mismatch')
            for a,b in zip(local,reported):match(a,b)
        elif isinstance(local,Q):
            valid(type(reported)is str and Q(reported)==local,'exact value mismatch')
            checked+=1
        else:
            valid(type(local)==type(reported) and local==reported,'status or count mismatch')
            checked+=1
    valid(set(public['summary'])==set(public['rows'])==set(SETS),'list integrity')
    match(result['joint'],public['joint'])
    for label in SETS:
        match(result['summary'][label],public['summary'][label])
        for r,v in zip(result['rows'][label],public['rows'][label],strict=True):
            j=r['index']
            match(j,v['sequence'])
            match(j//2,v['block'])
            match(label,v['group'])
            match(DUE[4*j],v['first'])
            match(r['status']=='paired',v['supported'])
            valid(type(v['errors'])is list,'evidence of omissions')
            if r['status']=='missing':
                valid(v['errors'] and min(x[0]for x in v['errors'])==r['which'],'wrong first omission')
                valid('cases' not in v and 'gates' not in v,'score for missing row')
            else:
                valid(not v['errors'],'scored despite missing data')
            match(r['status'],v['state'])
            match(r['chosen'],v['chosen'])
            match(r['members'],v['eligible'])
            if r['members'] is not None:
                rows=lambda stage,token:observations[4*j+stage]['rows'][token][0]
                mid=lambda stage,token:sum(exact(rows(stage,token)[k])for k in ('ask','bid'))/2
                pred={name:mid(1,name)/mid(0,name)-1 for name in r['members']}
                match(pred,v['scores'])
            if r['chosen']:
                coin=r['chosen']
                match(rows(1,coin)['passed'],v['decision_pass'])
                match(r['yes'],v['decision_yes'])
                match(r['signal'],v['signal'])
            if r['status']=='empty':valid('cases' not in v,'score on an empty list')
            if r['status'] in ('single','paired'):
                entry=rows(2,coin)
                sale=rows(3,coin)
                match(entry['yes'],v['entry_yes'])
                match(entry['passed'],v['entry_pass'])
                match(exact(entry['ask']),v['entry'])
                match(exact(sale['bid']),v['sale'])
                for pos,item in (('entry_min',entry),('sale_min',sale)):
                    minimum=item['min_order']
                    valid(type(v[pos])is not bool and v[pos]==minimum,'minimum mismatch')
                for local,sent in [('necessary','necessary'),('gates','gates'),('cases','cases'),
                                  ('midpoint','mid'),
                                  ('waiting','delayed'),('durable','durable')]:
                    match(r[local],v[sent])
    return {'verified_fields':checked,'through':through,'pin':pin,'release':release_digest,
            'common':result['joint'],'status':{k:v['criteria']for k,v in result['summary'].items()}}
