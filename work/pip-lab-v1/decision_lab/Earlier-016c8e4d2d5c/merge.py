"""Reconcile overlaps before serialization, including missing sale estimates."""
from readouts import *
import gzip

def archived():
    result=original()
    pin={'opening.json':'e64095b8bb1250b894c3c10d7d9b0eb01f7fe37d118287bb5429ff968bf4b03d',
         'late.json':'d68a886f083c2256cf981ad6ab1c4454659b22cbc4a19ab44789b88603fbc0bc',
         'Supplement.json':'fc58505e070570653df5ab83e25cf62d25c6682ae5e85cf871475cec1bac6864'}
    result += [pool('teams/pools_later',n,t,pin) for n,t in [('opening','00:33'),('late','23:43')]]
    ordered=sorted(result,key=lambda x:x['clock'])
    require(len({r['clock'] for r in ordered})==4,'clock IDs')
    for r in ordered:
        require(all(v is not None and v<589000 for z in r['cases'].values()for v in z['instant']),'instant outcome changed')
    return ordered

def longer():
    result=baseline()
    folder='teams/relative_cash'
    files=data(folder,'Computed.json',{'Computed.json':'ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb'})['files']
    accounts=data(folder,'Accounts.json',files)
    require(len(accounts)==20,'account count')
    for key,z in result.items():
        w,c=key.split('-')
        for mode in ['Absolute','Relative','Keep','Hold']:
            a=account(single(accounts,mode=mode,cost=c,window=w,excluded=''))
            if mode in z:require(a==z[mode],'control disagreement')
            z[mode]=a
    return result

def conversions(pools):
    folder='teams/reverse_costs'
    pin={'Replay.json':'a91a212bedb7d31456f744db6b45f2b34112620fc15d3fded4ec36af5b543742'}
    replay=data(folder,'Replay.json',pin)['intervals']
    out={version:[]for version in ('unchanged','post_buy')}
    for n,t in [('opening','00:10'),('late','23:20')]:
        sample=single(pools,clock=t)
        p=replay[n];f=p['funding']
        require(f['funding_both']==sample['october'] and f['provisional_minimum']==sample['admission']['minimum_required'],'funding')
        blob=gzip.decompress(data(folder,'Grid-'+n+'.csv.gz'))
        require(sha(blob)==p['csv_sha256'],'source changed')
        groups={}
        for row in csv.DictReader(io.StringIO(blob.decode())):
            k=(row['reserves'],int(row['rank']))
            if int(row['cut_bps'])<=75:
                items=groups.setdefault(k,[])
                require(int(row['cut_bps'])==len(items) and row['sample']==n and row['state']=='priced','missing cases')
                net=int(row['after_network_micro'])
                require(net==int(row['before_network_micro'])-2*f['network_leg'],'fees')
                items.append(net)
        require(len(groups)==6 and all(len(a)==76 for a in groups.values()),'cost grid')
        for rank in [1,2,3]:
            for version in out:
                r=groups[version,rank]
                if version=='post_buy':
                    require(r[75]==sample['cases']['75']['instant'][rank-1],'anchor disagreement')
                out[version].append({'clock':t,'rank':rank,'fee':f['network_leg']*2,'returns':r})
    for version,a in out.items():
        limits=[max(i for i,v in enumerate(z['returns']) if v>=589000)for z in a]
        rounding=[max(i for i,v in enumerate(z['returns'])if v+z['fee']>=599600)for z in a]
        require(limits==[68,63,48,62,67,67] and min(rounding)==(46 if version=='unchanged' else 47),'boundaries')
    return out

if __name__=='__main__':
    x=archived()
    print(len(x),len(conversions(x)),len(longer()),len(SOURCES))
