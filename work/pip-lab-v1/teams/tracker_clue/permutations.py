"""Additional synthetic controls using distinct typed symbols and textual view names."""
import hashlib,itertools,json,sys,types,copy
from pathlib import Path
from dataclasses import dataclass
from collections import Counter
HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME))
import probe,views
check=probe.check

@dataclass(frozen=True)
class Key:
    value:str
    def __str__(self):return self.value
    def __bytes__(self):return self.value.encode().ljust(32,b'!')[:32]

class SymbolicResolver:
    @staticmethod
    def find_program_address(seeds,dex):
        matched=seeds==[b'user_volume_accumulator',bytes(Key(probe.OWNER))] and dex==Key(probe.DEX)
        return Key(probe.TARGET if matched else 'unrelated'),0

def typed_dispatch(env,q):
    context=probe.dispatch.__globals__.copy()
    context['Symbol']=Key
    perform=types.FunctionType(probe.dispatch.__code__,context)
    check(Key('a')!='a' and str(Key('a'))=='a')
    env['_pub']=Key
    env['Pubkey']=SymbolicResolver
    branch=env.copy()
    def verify_loaded(message,tables,loaded):
        for lookup in message.address_table_lookups:lookup.account_key=Key(lookup.account_key)
        for table in tables:table.key=Key(table.key)
        return env['_check_loaded'](message,tables,loaded)
    branch['_check_loaded']=verify_loaded
    return perform(branch,q)

def reindex(q,permutation,loaded):
    """Create independent reply and compiled orderings. No keys or addresses are read."""
    original,_=views.positions(q)
    old={k:(q['sim']['preBalances'][j],q['sim']['postBalances'][j]) for k,j in original.items()}
    unchanged=['passive-u','passive-v','passive-w']
    if loaded:
        a,b,c,d=permutation
        q['static']=[probe.OWNER,'pool','side-write',unchanged[0]]
        q['static_writable']=3
        q['lookups']=[('second',[2,0],[1]),('first',[2,1],[0])]
        q['tables']={'first':[unchanged[2],d,c],'second':[b,unchanged[1],a]}
        q['sim']['loadedAddresses']=dict(writable=list(permutation),readonly=unchanged[1:])
        order=q['static']+list(permutation)+unchanged[1:]
    else:
        q['static']=[probe.OWNER,'pool','side-write',*permutation,*unchanged]
        q['static_writable']=7
        q['lookups']=[]
        q['tables']={}
        q['sim']['loadedAddresses']=dict(writable=[],readonly=[])
        order=q['static']
    q['keys']=[probe.TARGET,'pool','side-write']
    q['rows']=[q['rows'][2],q['rows'][1],None]
    for f,i in [('preBalances',0),('postBalances',1)]:
        q['sim'][f]=[old.get(k,(7,7))[i] for k in order]
    check(not views.quality(q))
    check(sum(q['sim']['preBalances'])-sum(q['sim']['postBalances'])==probe.F)
    return q

def cases():
    for loaded,bridge,variant,unchanged in itertools.product((False,True),repeat=4):
        for order in itertools.permutations([probe.TARGET,'other','setup','aux']):
            q=probe.fixture(wrapped=bridge,growth=0 if unchanged else probe.X)
            if variant:q['program_variant']='extended'
            q=views.enrich(q)
            q=reindex(q,order,loaded)
            answer='tracker unchanged' if unchanged else 'tracker increase'
            yield 'coherent',q,answer,answer
            for at in range(1,4 if bridge else 3):
                contradicted=copy.deepcopy(q)
                contradicted['sim']['accounts'][at]['lamports']+=1
                check(views.quality(contradicted)=={'post mismatch'})
                yield 'contradiction',contradicted,answer,'more'
            # Permute account views, never the trusted monitored address list.
            swapped=copy.deepcopy(q)
            r=swapped['sim']['accounts']
            r[1],r[2]=r[2],r[1]
            check(views.quality(swapped)=={'post mismatch'})
            yield 'swapped',swapped,answer,'more'
            # A shifted lookup echo contradicts the compiled order and fails before the notice.
            if loaded:
                stale=copy.deepcopy(q)
                stale['sim']['loadedAddresses']['writable'].reverse()
                yield 'contradictory loaded order',stale,'prior guard','prior guard'

def exercise(classify,revision=False):
    counts=Counter()
    for name,q,initial,proposed in cases():
        observed=classify(q)
        expected=proposed if revision else initial
        check(observed==expected,(name,observed,expected))
        counts[name]+=1
    return dict(counts)

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    check(sys.argv[1:] in (['record'],['verify'],['check']))
    env=probe.candidate(True)
    observations=exercise(lambda q:typed_dispatch(env,q))
    outcome=dict(synthetic_only=True,tests=observations,
        source={f:probe.sha(HOME/f) for f in ('permutations.py','views.py','probe.py','clue.py','V3.json','Views.json')})
    packet=(json.dumps(outcome,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()
    path=HOME/'Typed.json'
    if sys.argv[1]=='record':
        with path.open('xb') as f:f.write(packet)
    if sys.argv[1]!='check':check(path.read_bytes()==packet)
    print(observations,hashlib.sha256(packet).hexdigest())

