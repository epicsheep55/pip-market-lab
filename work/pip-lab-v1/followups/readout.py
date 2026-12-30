from pathlib import Path
import json,sys,hashlib
def need(v):
    if not v:raise ValueError('original evidence')
def h(b):return hashlib.sha256(b).hexdigest()
here=Path(__file__).resolve().parent
lab=here.parent
def get(n):return json.loads((lab/n).read_bytes())
def save(n,b):
    t=here/n
    if not t.exists():
        with t.open('xb')as f:f.write(b)
    need(t.read_bytes()==b)
need(sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated)
t=get('followups/Checked-10.json')
q=get('followups/Independent-10.json')
original=(here/'README.md').read_bytes()
need(t['report']==q['report']==h(original)=='4f4189f2652409be13b8dc26acf28dc8db6005fc41cfd190ca80187885757a8a')
need(t['code']==h((here/'compare.py').read_bytes()))
for f,v in t['inputs'].items():need(v==h((lab/f).read_bytes()))
for r in q['checks']:
    need(r['exit_code']==0 and r['input']in t['inputs'].values() and h((lab/r['independent']).read_bytes())==r['sha256'])
total=get('quote_lots/Total-10.json')
windows=[get(f'quote_lots/Pair-{i}.json')['outcome']['scan'] for i in range(10)]
counts=[w['rows']for w in windows]
used=sum(counts);other=sum(w['excluded'].get('reference_or_other',0)for w in windows)
need(not total['missing'] and used==total['available']['scan']['rows']==4242 and other==2693)
need(counts[6:]==[0]*4 and min(counts[:6])>0)
need(sum(w['approved'] for w in windows)==9)
changes={
 'The quote check covers 10 separate two-hour periods':f'Of {used:,} eligible reviews, nine received approval. For the four starts that qualified for a follow-up, we found no later price for the same quantity in either time window. Profit and loss remain unknown.\n\nThe reader excluded {other:,} reference or other reviews. From 13:30 through 21:30 UTC the final four periods had no eligible observations. All ten periods were read. A zero in those rows concerns eligible observations only. The scanner could still evaluate examples.\n\nThe quote check covers 10 separate two-hour periods',
 '1 strong starts remained.':'only one strong start remained.',
 'The two rules shared 1 starts.':'The two rules shared one start.',
 'The first rows for the two delays concern an approved start whose first return lacked a quote.':'The rows labeled first for each delay concern approved starts whose first return lacked a quote.'
}
txt=original.decode('utf-8')
for before,after in changes.items():
    need(txt.count(before)==1)
    txt=txt.replace(before,after)
txt+='\n[Original counts and language](README.md) · [Display check](Readout.json)\n'
b=txt.encode()
save('Readout.md',b)
proof=dict(original=t['report'],display=h(b),changes=changes,rows=counts,references_excluded=other,program=h(Path(__file__).read_bytes()))
save('Readout.json',(json.dumps(proof,indent=2,sort_keys=True)+'\n').encode())
print(h(b),used,other,len(t['inputs']),len(q['checks']))
