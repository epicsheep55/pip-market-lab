from pathlib import Path
import hashlib,json,datetime as dt,sys
assert sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
base=here.parents[1]
paths=['teams/cost_now/Plan.md','teams/cost_now/freeze.py','teams/venue_fit/README.md','teams/price_room/README.md','teams/affordable_path/README.md','fee_model/README.md','sol_case/Plan.md','sol_case/README.md','sol_case/Ledger.json','sol_case/Outcomes.json','sol_cost/Cells.json','sol_cost/Plan.md','sol_cost/README.md','sol_cost/reprice.py','direct_hour/Plan.md','direct_hour/Timing.md','direct_hour/prices.py']+[f'direct_hour/Part-{i:02}.json' for i in range(18)]
def pins():
    return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() if (base/p).is_file() else None for p in paths}
if __name__=='__main__':
    f=here/'Freeze.json'
    if not f.exists():
        with f.open('x',encoding='utf8') as o:
            json.dump(dict(at=dt.datetime.now(dt.UTC).isoformat(),files=pins()),o,sort_keys=True,indent=2)
    assert json.loads(f.read_text())['files']==pins()
    print(f.read_text()[:270],len(paths))
