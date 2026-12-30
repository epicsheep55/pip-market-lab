"""Count attainable extra names on artificial, fixed common screens only."""
from itertools import product


def maximum(options):
    """One capacity per screen and one per additional mint. No lookahead for the branch."""
    if len(options)>12:
        raise ValueError("More than twelve positions")
    taken={}
    def add(i,visited):
        for name in options[i]:
            if name in visited:
                continue
            visited.add(name)
            if name not in taken or add(taken[name],visited):
                taken[name]=i
                return True
        return False
    for i in range(len(options)):
        add(i,set())
    # Independent upper certificate. Every subset must fit its neighbors,
    # while every position outside the subset can contribute at most one.
    bound=len(options)
    for bits in range(1<<len(options)):
        neighbors=set()
        for i,row in enumerate(options):
            if bits>>i & 1:
                neighbors.update(row)
        bound=min(bound,len(options)-bits.bit_count()+len(neighbors))
    assert len(taken)==bound and len(set(taken.values()))==bound
    assert all(mint in options[i] for mint,i in taken.items())
    return bound


def compare(screens):
    """Only input ordinals. Positive flow tiers and eligibility are precomputed upstream.

    Each screen is (state, baseline, outsiders). Baseline = (name, flow, protected),
    in frozen slot order. Outsiders = (name, flow) prequalified in original rank order.
    A protection flag includes current and earlier surge or readiness.
    """
    if not 1<=len(screens)<=12:
        raise ValueError("Expected up to twelve original positions")
    seen=set()
    branch=set()
    protected=set()
    graph=[]
    exposure=[]
    inserted=[]
    victim_slots=0
    for i,(state,original,outsiders) in enumerate(screens,1):
        if state in ("partial","missing"):
            break
        if state not in ("complete","empty") or (state=="empty")!=(len(original)==0):
            raise ValueError("Undeclared screen")
        if len(original)>3 or (state=="empty" and outsiders):
            raise ValueError("Position shape")
        current=[n for n,_,_ in original]
        if (len(set(current))!=len(current) or len(set(n for n,_ in outsiders))!=len(outsiders)
                or any(n in current or type(q) is not int or not 1<=q<=3 for n,q in outsiders)):
            raise ValueError("Not a distinct prequalified alternative")
        old_flow=[]
        for j,(n,q,flag) in enumerate(original):
            if type(flag) is not bool or type(q) is not int or not 0<=q<=3:
                raise ValueError("Unknown protection or flow")
            if flag or q==3:
                protected.add(n)
            if j>0 and n in seen and n not in protected:
                old_flow.append((q,-j))
        victim_slots+=len(old_flow)
        selected=current.copy()
        options=[]
        if old_flow:
            strength,negative_slot=min(old_flow)
            options=[(n,q) for n,q in outsiders if n not in seen and q>=strength]
            eligible=[row for row in options if row[0] not in branch]
            if eligible:
                winner=max(eligible,key=lambda row:row[1])[0]
                selected[-negative_slot]=winner
                inserted.append((i,winner))
        graph.append([n for n,_ in options])
        exposure.append(bool(options))
        assert not current or selected[0]==current[0]
        assert len(current)==len(selected)
        seen.update(current)
        branch.update(selected)
        assert seen<=branch
    # Retrospective scoring is separate from the strictly forward branch.
    remaining=[[n for n in row if n not in seen] for row in graph]
    cap=maximum(remaining)
    gross=len(inserted)
    early=sum(n in seen for i,n in inserted)
    gain=len(branch-seen)
    assert gain==gross-early and gain<=cap<=sum(exposure)
    complete=len(graph)==12
    return dict(supplied=len(screens),prefix=len(graph),baseline=len(seen),alternative=len(branch),
                repeat_slots=victim_slots,opportunity_positions=sum(exposure),swaps=gross,
                pulled_forward=early,net=gain,ceiling=cap,
                retained_over_ceiling=[gain,cap] if cap else None,
                verdict=("withheld" if not complete else "met" if gain>=2 else "below_two"),
                diagnosis=("prefix_only" if not complete else "input_limited" if cap<2 else
                           "selection_shortfall" if gain<2 else "observed_two_or_more"))


def proof():
    # Validate both formulas by brute force on every labeled three-by-four graph.
    for mask in range(4096):
        graph=[[x for x in range(4) if mask>>(4*i+x)&1] for i in range(3)]
        exhaustive=max(len(set(t)-{None}) for t in product(*([None]+r for r in graph)))
        assert maximum(graph)==exhaustive
    def row(tail="R",options=(),protect=False,tier=1):
        return ("complete",[("L",1,False),("P",1,True),(tail,tier,protect)],list(options))
    empty=("empty",[],[])
    def full(*rows):
        return compare([*rows]+[empty]*(12-len(rows)))
    common=row()
    x=row(options=[("X",1)])
    y=row(options=[("Y",1)])
    either=row(options=[("X",1),("Y",1)])
    extreme=row(options=[("X",1)],tier=2)
    branch=full(common,x,row("X",options=[("Y",1)]))
    shared=full(common,x,x)
    greedy=full(common,either,x)
    different=full(common,x,y)
    protected=full(row(protect=True),x)
    earlier=full(common,x,row("X"))
    premium=full(common,extreme)
    interrupted=compare([common,x,y,("partial",[],[]),empty])
    assert branch["ceiling"]==0 and branch["net"]==0
    assert shared["opportunity_positions"]==2 and shared["ceiling"]==1
    assert greedy["net"]==1 and greedy["ceiling"]==2
    assert different["net"]==2 and different["verdict"]=="met"
    assert earlier["pulled_forward"]==1 and earlier["net"]==0
    assert protected["swaps"]==premium["swaps"]==0
    assert interrupted["net"]==2 and interrupted["verdict"]=="withheld"
    return dict(graphs=4096,shared=shared,greedy=greedy,complete=different,interruption=interrupted,
                earlier_only=earlier,protected=protected,weaker= premium,branch_only_repeat=branch)
