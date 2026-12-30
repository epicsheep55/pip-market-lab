"""Verify the retrospective bound without invoking a selector or obtaining any new data."""
from itertools import product


def proof(independent):
    op=independent["check_source"]()
    label=independent["row"]
    event=independent["event"]
    bound=independent["bound"]
    shared=[label(1),label(2),label(3)]
    relevant=inefficient=0
    for key in range(1<<12):
        # Enumerate every set of three screens, each with any subset of four
        # unseen choices. All have equal tier. Only original stable order differs.
        possible=[tuple(j+4 for j in range(4) if key>>(4*i+j)&1) for i in range(3)]
        brute=max(len(set(seq)-{None}) for seq in product(*[(None,)+x for x in possible]))
        assert bound(possible)==brute
        events=[event(1,shared)|dict(chosen=[1,2,3],edges=0)]
        introduced=set()
        for i,names in enumerate(possible,2):
            current=[n for n in names if n not in introduced]
            if current:
                introduced.add(current[0])
            events.append(event(i,shared,[label(n) for n in names])|
                   dict(chosen=[1,2,current[0] if current else 3],edges=2*len(current)))
        events.extend(event(i,[],state="empty")|dict(chosen=[],edges=0) for i in range(5,13))
        studied=op["evaluate"](events)
        assert studied["upper"]==brute and studied["additional"]==len(introduced)
        assert studied["control_lost"]==0 and studied["only_earlier"]==0
        relevant+=int(brute>=2)
        inefficient+=int(brute>=2 and len(introduced)<2)
    return dict(all_three_screen_four_choice_graphs=4096,graphs_allowing_two=relevant,
                examples_greedy_below_two_with_room=inefficient,
                note="Enumerated artificial graphs are logical tests. Frequencies do not estimate event probabilities.")
