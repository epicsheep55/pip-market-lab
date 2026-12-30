"""PIP-78 independent arithmetic and aggregate checks. No file or service access."""
from collections import Counter
from fractions import Fraction
from itertools import product
from math import ceil, floor

GROUPS=('first','approved','risk','quoted','all_approvals')
KINDS=('usdc','wrapped','other','elsewhere')
QUOTES=('bound','unbound')
REASONS={'tie','history','conflict','missing','unbound','bound','invalid','unavailable','unsupported'}
CLASSES={'unknown','impossible','smaller','room'}
CASES=tuple(product((45,60,75),(165,170),(0,1,2),(0,90,160)))
FLOOR,CAP=420000,820000


def need(value,label):
    if not value:
        raise ValueError('PIP-78 '+label)


def mapping(v,label,keys=None):
    need(type(v) in (dict,Counter) and all(type(k) is str for k in v),label+' mapping')
    if keys is not None:
        need(set(v)==set(keys),label+' fields')


def count(v,label):
    need(type(v) is int and v>=0,label+' count')


def ticket(p):
    return type(p) is int and FLOOR<=p<=CAP


def parse(key):
    if key=='unknown':
        return None
    need(len(key)==7 and key[0]=='p' and key[1:].isascii() and key[1:].isdecimal(),'plan key')
    value=int(key[1:])
    need(ticket(value),'plan interval')
    return value


def limits(entry,exit_fee):
    """Inputs are nanodollars. Return the component minima and cap in microdollars."""
    count(entry,'entry')
    count(exit_fee,'exit')
    # Solve for principal directly. Strict equality is excluded only on the mark test.
    mark=floor((Fraction(85,100)*entry+exit_fee)/Fraction(120))+1
    reverse=ceil(Fraction(40*exit_fee,1000))
    hi=CAP-ceil(Fraction(entry,1000))
    lo=max(FLOOR,mark,reverse)
    return dict(entry_nano=entry,exit_nano=exit_fee,mark_minimum=mark,
                reverse_minimum=reverse,minimum=lo,maximum=hi,feasible=lo<=hi)


def bounds(case):
    need(type(case) is tuple and all(type(k) is int for k in case) and case in CASES,'case')
    spot,width,owners,tracker=case
    # Independent component costs already include each account's own 128-byte overhead.
    lamports={165:754475,170:767350,90:561350,160:741600}
    allocations=([width,165][:owners])+([tracker] if tracker else [])
    exit_fee=50000*spot
    return limits(exit_fee+spot*sum(lamports[x] for x in allocations),exit_fee)


def key(case):
    p,w,n,t=case
    return f's{p}_w{w}_n{n}_t{t}'


def classify(offer,threshold):
    if not ticket(offer):
        return 'unknown'
    if not threshold['feasible'] or offer<threshold['minimum']:
        return 'impossible'
    return 'room' if offer<=threshold['maximum'] else 'smaller'


def validate_counts(data):
    mapping(data,'groups',GROUPS)
    for g,items in data.items():
        mapping(items,g,KINDS)
        for kind,cell in items.items():
            mapping(cell,g+' '+kind,('n','recorded','plans'))
            count(cell['n'],'size')
            for field in ('recorded','plans'):
                hist=cell[field]
                mapping(hist,field)
                for k,v in hist.items():
                    need(type(v) is int and v>0,field+' multiplicity')
                    if field=='plans':
                        parse(k)
                    else:
                        need(k in REASONS,'quote category')
                need(sum(hist.values())==cell['n'],field+' denominator')
            r=set(cell['recorded'])
            if g=='quoted':
                need(r<={'bound','unbound','history','tie'},'quoted quality')
            if kind in ('usdc','wrapped'):
                need('unsupported' not in r,'supported asset')
            else:
                need(not r.intersection(QUOTES),'unsupported asset')
                if kind=='elsewhere':
                    need(not r.intersection(('conflict','unsupported')),'wrong venue')
    for kind in KINDS:
        first,approval,risk,quoted,repeated=(data[g][kind] for g in GROUPS)
        need(approval['n']<=risk['n']<=first['n'] and quoted['n']<=first['n'],'pool margin')
        need(bool(approval['n'])==bool(repeated['n']) and approval['n']<=repeated['n'],'approval margin')
        if kind not in ('usdc','wrapped'):
            need(quoted['n']==0,'unsupported quote')
        for field in ('plans','recorded'):
            need(Counter(approval[field])<=Counter(repeated[field]),'first approval subset')
        for group in (first,approval,risk,repeated):
            known=sum(group['recorded'].get(k,0) for k in QUOTES)
            need((int(known>0) if group is repeated else known)<=quoted['n'],'usable quote count')
        for k in QUOTES:
            need(first['recorded'].get(k,0)<=quoted['recorded'].get(k,0),'first usable quality')
        # A clean usable first observation must also be the selected quote in that pool.
        common=Counter(first['plans']) & Counter(quoted['plans'])
        need(sum(common.values())>=sum(first['recorded'].get(k,0) for k in QUOTES),'first usable plans')
    return True


def verify(counts,projections):
    """Verify summaries from sample/merge and project. Return True or raise ValueError."""
    validate_counts(counts)
    mapping(projections,'projections',GROUPS)
    settings={key(case):bounds(case) for case in CASES}
    for group in GROUPS:
        mapping(projections[group],'projection venues',KINDS[:2])
        for asset in KINDS[:2]:
            series=projections[group][asset]
            mapping(series,'scenario list',settings)
            raw=counts[group][asset]
            weights=[(parse(k),n) for k,n in raw['plans'].items()]
            for label,margins in settings.items():
                observed=series[label]
                mapping(observed,'projection',CLASSES)
                for n in observed.values():
                    count(n,'classified')
                wanted=dict.fromkeys(CLASSES,0)
                for offer,multiplicity in weights:
                    wanted[classify(offer,margins)]+=multiplicity
                need(sum(observed.values())==raw['n'] and dict(observed)==wanted,
                     'projection mismatch '+group+' '+asset+' '+label)
    return True


def verify_parent(counts,parent):
    """Supplemental checks against an existing PIP-70 counts object, never a reader."""
    validate_counts(counts)
    mapping(parent,'parent')
    need({'scan','groups','quoted_by_asset'}<=set(parent),'parent sections')
    mapping(parent['scan'],'scan')
    mapping(parent['groups'],'parent groups',GROUPS[:-1])
    mapping(parent['quoted_by_asset'],'parent quoted',('direct','wrapped'))
    def check_group(cells,expected):
        mapping(expected,'parent cell')
        need({'anchors','recorded','ticket','cents'}<=set(expected),'parent categories')
        count(expected['anchors'],'anchors')
        reasons,tiers,cents=Counter(),Counter(),Counter()
        total=0
        for x in cells:
            total+=x['n']
            reasons.update(x['recorded'])
            for label,n in x['plans'].items():
                p=parse(label)
                tiers[{None:'unusable',420000:'low',620000:'middle',820000:'high'}.get(p,'other')]+=n
                bucket='unusable' if p is None else 'other' if p%10000 else 'c'+str(p//10000)
                cents[bucket]+=n
        need(expected['anchors']==total,'parent anchors')
        for k,rebuild in [('recorded',reasons),('ticket',tiers),('cents',cents)]:
            mapping(expected[k],k)
            need(all(type(x) is int and x>0 for x in expected[k].values()) and
                 dict(expected[k])==dict(rebuild),'parent '+k)
    for g in GROUPS[:-1]:
        check_group(counts[g].values(),parent['groups'][g])
    for k,a in (('usdc','direct'),('wrapped','wrapped')):
        check_group([counts['quoted'][k]],parent['quoted_by_asset'][a])
    for f,g in [('approvals','all_approvals'),('pools','first')]:
        n=parent['scan'].get(f)
        count(n,'parent scan')
        need(n==sum(cell['n'] for cell in counts[g].values()),'parent '+f)
    return True


def verify_rollup(blocks,counts,projections):
    """blocks is a sequence of (zero-based period index, counts) for present periods."""
    verify(counts,projections)
    indexes=set()
    combined={g:{k:{'n':0,'recorded':Counter(),'plans':Counter()} for k in KINDS} for g in GROUPS}
    for i,row in blocks:
        need(type(i) is int and 0<=i<10 and i not in indexes,'repeated or invalid period')
        indexes.add(i)
        validate_counts(row)
        for g in GROUPS:
            for k in KINDS:
                src,dst=row[g][k],combined[g][k]
                dst['n']+=src['n']
                for field in ('plans','recorded'):
                    dst[field].update(src[field])
    need(indexes and counts==combined,'pool-period comparison')
    return True
