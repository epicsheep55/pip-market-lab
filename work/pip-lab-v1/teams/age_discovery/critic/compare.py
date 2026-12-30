"""Compare candidate receipts to archived and absent-input controls. Produces diagnostics only."""
from pathlib import Path
import hashlib,sys,json
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
def get(name):
    raw=(HERE/(name+'.json')).read_bytes()
    digest=sha(raw)
    if name=='Original':assert digest=='a22ba6ed743988228c027e205362d2ee66f5493c51b15fdce2198e1f996f0b5a'
    if name=='OriginalPressure':assert digest=='38b6ccbdad82bfbd70ae8c0def3f3490c36dbd0d6f8006dd82bf2067cff8569f'
    return digest,json.loads(raw)

def diff(tag):
    data={k:get(k) for k in ('Original','OriginalPressure',tag,tag+'Pressure')}
    base=data['Original'][1]
    trial=data[tag][1]
    pb=data['OriginalPressure'][1]
    pt=data[tag+'Pressure'][1]
    assert base['source']==pb['input'] and trial['source']==pt['input']
    assert base['cases'].keys()==trial['cases'].keys() and pb['pairs'].keys()==pt['pairs'].keys()
    def calls(a,b):
        return len(b['size'])-len(a['size'])
    def scan(a):
        return tuple(a[k] for k in ('accepted','watched','warm','resting','listed','latest','checked'))
    def unit(a,k):return 'a' in a[k]
    def d(k):return [name for name in base['cases'] if trial['cases'][name].get(k)!=base['cases'][name].get(k)]
    first=dict(changed={k:d(k) for k in ('groups','panel_reads','accepted','watched','warm','resting','context')},
        increases=[k for k,a in trial['cases'].items() if 'groups' in a and len(a['groups'])>len(base['cases'][k]['groups'])],
        repeated=[k for k,a in trial['cases'].items() if a.get('duplicate_count')])
    pressure={}
    for mode in ('valid','remove','stale','cross'):
        stats=pressure[mode]={}
        def note(key,case,flag):
            group=stats.setdefault(key,[])
            if flag:group.append(case)
        for title,ref in pb['pairs'].items():
            a,b,c=ref[mode],pt['pairs'][title][mode],ref['remove']
            note('changed',title,a!=b)
            note('count_increase',title,calls(a,b)>0)
            note('count_decrease',title,calls(a,b)<0)
            note('more_ids',title,sum(b['size'])>sum(a['size']))
            note('order_changed',title,b['ids']!=a['ids'])
            note('accepted_extra_a',title,unit(b,'accepted') and not unit(c,'accepted'))
            note('watch_extra_a',title,unit(b,'watched') and not unit(c,'watched'))
            note('accepted_missed_a',title,unit(c,'accepted') and not unit(b,'accepted'))
            note('watch_missed_a',title,unit(c,'watched') and not unit(b,'watched'))
            note('changed_renewal_a',title,b['listed'] is not None and c['listed'] is not None and b['listed']!=c['listed'])
            note('omission_delta',title,b['resting']!=c['resting'])
            note('warm_delta',title,b['warm']!=c['warm'])
            note('absent_state_diff',title,scan(b)!=scan(c))
    return dict(inputs={k:s for k,(s,_) in data.items()},checker=sha(Path(__file__).read_bytes()),
                first=first,pressure=pressure,fractional=trial['fractional'])

if __name__=='__main__':
    assert len(sys.argv) in (2,3)
    tag=sys.argv[1]
    assert tag.isidentifier()
    r=diff(tag)
    for mode,stats in r['pressure'].items():print(mode,{k:len(a) for k,a in stats.items() if a})
    print('first',r['first']['increases'],r['first']['repeated'])
    blob=(json.dumps(r,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Diff.json')
    if sys.argv[2:]==['--record']:
        with dest.open('xb') as f:f.write(blob)
    assert dest.read_bytes()==blob
    print(sha(blob))
