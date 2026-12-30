"""Compile one portable HTML report from a fixed, operator-supplied public aggregate."""
from pathlib import Path
import argparse
import json
import runpy

HERE=Path(__file__).resolve().parent
validate=runpy.run_path(str(HERE/'precision/aggregate.py'))['validate']


def panel(step,title,reports,checked,pairs,note):
    state=' class="absent"' if reports=='—' else ''
    return f"""<article{state}>
<p class="step">{step}</p>
<h3>{title}</h3>
<dl>
<div><dt>RugCheck reports</dt><dd>{reports}</dd></div>
<div><dt>Candidates checked</dt><dd>{checked}</dd></div>
<div><dt>Quote pairs</dt><dd>{pairs}</dd></div>
</dl>
<p class="note">{note}</p>
</article>"""


def render(first_after=None):
    template=(HERE/'template.html').read_text(encoding='utf8')
    assert template.count('@@SCANS@@')==1
    scans=[
        panel('Before release','Cycle 17664','0/3','0/3','0',
              'Three reports timed out. Pip skipped all three price checks for safety.'),
        panel('Natural recovery','Cycle 17683','2/2','1/2','1',
              'Both prices were available for one candidate. A macro veto blocked entry.')
    ]
    if first_after is None:
        scans.append(panel('After release','Awaiting the first scan','—','—','—',
                           'The first result is missing from this report. Dashes mean unknown.'))
    else:
        record=validate(first_after)
        if record is None:
            raise ValueError('Invalid first-scan aggregate. No report produced.')
        n=record['candidates']
        note=('This scan reviewed no candidates. Price checks were untested.' if not n else
              'No candidate reached a price check. Quote availability remains unknown.' if not record['checked'] else
              'No check returned both prices. The totals alone do not explain why.' if not record['pairs'] else
              'These pairs were recorded at review. A single scan cannot establish a release effect.')
        scans.append(panel('After release','Cycle '+str(record['cycle']),f"{record['reports']}/{n}",
                           f"{record['checked']}/{n}",str(record['pairs']),note))
    return template.replace('@@SCANS@@','\n'.join(scans))


def unique(items):
    d=dict(items)
    if len(d)!=len(items):
        raise ValueError('Duplicate public field')
    return d


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--first',metavar='JSON',help='A single fixed aggregate. Omit for missing data.')
    args=parser.parse_args()
    row=json.loads(args.first,object_pairs_hook=unique) if args.first is not None else None
    if args.first is not None and row is None:
        parser.error('Omit --first for missing data')
    page=render(row)
    dest=HERE/('PriceChecks.html' if row is None else 'FirstScan.html')
    if dest.is_symlink():
        raise ValueError('Expected a local output')
    with dest.open('x',encoding='utf8',newline='\n') as out:
        out.write(page)
    print(dest.name)


if __name__=='__main__':
    main()
