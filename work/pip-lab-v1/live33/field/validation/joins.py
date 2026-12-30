"""How many saved polls could attach to a different scan using only counts and health?"""
from pathlib import Path
import runpy

C = runpy.run_path(str(Path(__file__).with_name('check.py')))
require = C['require']


def verify(screens, samples):
    ties, rejects, unique, intervals = {}, 0, 0, {}
    for cycle, http in samples.items():
        m = http['monitor']
        key = (http['candidates'], m['skipped'], m['requested'], m['failed'], m['complete'],
               http['state'], http['recent'])
        ties[cycle] = []
        for k, row in screens.items():
            c = row['counts']
            equivalent = key == (c['candidates'], row['skipped'], c['requested'], row['failed'],
                                 c['complete'], row['state'], row['quote_health'])
            if equivalent:
                ties[cycle].append(k)
            try:
                C['served'](row, http)
            except ValueError as exc:
                require(k != cycle and str(exc) == 'served_publication', 'wrong rejection')
                rejects += 1
            else:
                require(k == cycle and equivalent, 'false alignment')
                unique += 1
        row = screens[cycle]
        after = screens.get(cycle + 1, {}).get('at')
        start = row['counts']['now_ms']/1000
        require(http['before'] > start, 'order not guaranteed after screen')
        require(after and http['after'] < after, 'possible next publication')
        intervals[str(cycle)] = dict(after_screen_ms=round((http['before']-start)*1000, 3),
                                     before_next_ms=round((after-http['after'])*1000, 3))
    return dict(counts_and_state_matches={str(k):v for k,v in ties.items()},
                possible_links=sum(map(len,ties.values())), same_publication=unique,
                rejected_elsewhere=rejects, margins=intervals)
