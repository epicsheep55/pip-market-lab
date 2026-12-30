"""Synthetic-only tests for the fixed 21-cell path review."""
from path_choice import *
from dataclasses import replace

# Each row is a fictional triple. No public or recorded measurements are used.
GRID=[["N",None,None],
      ["D",None,None],
      ["W",950000,890000],
      ["T",823064,990000],
      ["L",None,900000],
      ["H",800000,823064],
      ["H",823064,823063],
      ["H",890000,830000],
      ["H",800000,821000],
      ["H",None,850000],
      ["H",None,810000],
      ["H",800000,None],
      ["H",823064,None],
      ["H",None,None],
      ["H",823063,823063],
      ["H",823063,823064],
      ["H",823064,869305],
      ["H",823064,869306],
      ["H",776821,803000],
      ["H",776822,800000],
      ["D",723662,None]]

def build():
    opening={'N':(None,None),'D':(700000,None),'W':(None,700000),'T':(700000,700000),
             'L':(710000,700000),'H':(700000,710000)}
    rows=[]
    for (i,c),(state,d,v) in zip(KEYS,GRID):
        a,b=opening[state]
        o=Opening(Entry(None if state=='N'else 800,a),Entry(None if state in ('D','N')else 809,b))
        rows.append(Case(i,c,o,(d,v)))
    return rows

def expect_bad(fn):
    try: fn()
    except (ValueError,TypeError):
        return
    raise AssertionError("invalid accepted")

def check():
    x=build()
    whole=run(x)
    assert whole==run(reversed(x))
    common,special=whole['cases'].values()
    assert TWO==F('823063.65425') and ONE==F('776821.8815')
    assert TWO-ONE==F('46241.77275')
    assert TWO-50000*LAM==F('819999.15425')
    assert TWO-50000*LAM+13*LAM<=820000<TWO-50000*LAM+14*LAM
    assert common['support']=={'no support':1,'direct only':2,'via only':1,'immediate tie':1,'direct preferred':1,'different':15}
    assert common['completion']=={'both abstain':1,'shared unknown':2,'shared priced':3,'both priced':10,'A only':2,'B only':2,'neither priced':1}
    assert common['count_difference']==(-2,4) and special['count_difference']==(-8,-2)
    assert common['counts_A']=={'abstain':1,'unknown':5,'positive':8,'nonpositive':7}
    assert common['counts_B']=={'abstain':1,'unknown':5,'positive':7,'nonpositive':8}
    assert special['counts_B']=={'abstain':1,'unknown':5,'positive':13,'nonpositive':2}
    assert common['net_comparisons']=={'higher':7,'lower':2,'equal':1}
    assert special['net_comparisons']=={'higher':1,'lower':9}
    assert F(common['mean_micro'])==F('12590.4')
    assert F(special['mean_micro'])==F('-33651.37275')
    for report,axis,lo,hi in (
        (common,'time',(-3,0),(2,5)),(common,'name',(-3,0),(2,3)),
        (special,'time',(-8,-5),(-3,0)),(special,'name',(-6,-5),(-2,0))):
        assert report['leave_one_'+axis]['lower_range']==lo
        assert report['leave_one_'+axis]['upper_range']==hi
    assert contrast(x[16],CHARGES['asymmetric'])[-1]==F('-.77275')
    assert contrast(x[17],CHARGES['asymmetric'])[-1]==F('.22725')
    # Enumerate all completions of unknown *selected* path outcomes under each
    # fictional state. Use a single latent sign for a shared choice.
    missing=sorted({(index,role)for index,c in enumerate(x)for role in choice(c.opening)[:2]
                    if role is not None and c.later[role]is None})
    assert len(missing)==8
    differences={s:set()for s in CHARGES}
    for values in product((1,1000000),repeat=len(missing)):
        y=list(x)
        for (index,role),mark in zip(missing,values):
            revised=list(y[index].later)
            revised[role]=mark
            y[index]=replace(y[index],later=tuple(revised))
        revised=run(y)
        assert revised['opening_digest']==whole['opening_digest']
        for name,tables in revised['cases'].items():
            # A second computation using the fixture's literal H rather than
            # the selector or its chosen indices.
            independent=sum(int(c.later[1]>=823064)-int(c.later[0]>=(823064 if name=='common'else 776822))
                            for g,c in zip(GRID,y)if g[0]=='H')
            assert tables['count_difference']==(independent,independent)
            differences[name].add(independent)
    assert differences=={'common':set(range(-2,5)),'asymmetric':set(range(-8,-1))}
    # Structural cases and adversarial type checks.
    assert run([replace(x[0],time=i,name=n)for i,n in KEYS])['cases']['common']['count_difference']==(0,0)
    ties=[replace(x[3],time=i,name=n,later=(None,950000))for i,n in KEYS]
    t=run(ties)['cases']['common']
    assert t['count_difference']==(0,0) and t['decision']=='no different choices'
    assert t['counts_A']=={'unknown':21} and t['mean_micro']is None
    blocked=replace(x[2],later=(10000000,None))
    assert choice(blocked.opening)==(1,1,'via only')
    assert contrast(blocked,CHARGES['common'])[4]==(0,0)
    assert contrast(x[13],CHARGES['common'])[4]==(-1,1)
    expect_bad(lambda:run(x[1:]))
    expect_bad(lambda:run(x+[x[-1]]))
    expect_bad(lambda:choice(x[0]))
    expect_bad(lambda:replace(x[0],later=(10,None)))
    expect_bad(lambda:replace(x[-1],later=(True,None)))
    expect_bad(lambda:replace(x[-1],time=2))
    expect_bad(lambda:Opening(Entry(100,100),None))
    for invalid in [True,False,1.0,'2',-1,0]:
        expect_bad(lambda:Entry(invalid,None))
        expect_bad(lambda:replace(x[3],later=(invalid,None)))
    for bad in [True,False,P,P+1,-1,0]:
        expect_bad(lambda:Entry(10,bad))
    joint=set()
    for states in product((1,776822,823064),repeat=3):
        for wraps in product((1,823064),repeat=3):
            direct=iter(states)
            wrapped=iter(wraps)
            score1,score2=0,0
            for g in GRID:
                if g[0]!='H':continue
                d,v=g[1:]
                if d is None:d=next(direct)
                if v is None:v=next(wrapped)
                score1+=int(v>=823064)-int(d>=823064)
                score2+=int(v>=823064)-int(d>=776822)
            assert score2==score1-6-states.count(776822)
            joint.add((score1,score2))
    assert joint=={(p,p-6-b)for b in range(4)for p in range(b-2,5)}
    return dict(time_token_cases=21,latent_completions=2**len(missing),independent_rescores=512,
                joint_scenarios=216,joint_pairs=len(joint),
                common=common['count_difference'],alternative=special['count_difference'])

if __name__=='__main__':print(check())
