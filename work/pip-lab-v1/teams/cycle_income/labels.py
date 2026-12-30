"""First rendering retained. Space the negative tick on the weekly panel."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HOME,require,interpreter,read,sha,save
import json
original="a2776301b179eadcd01695b0fc5a73cc9309286b30c6efe008372852753a21f0"
if __name__=="__main__":
    interpreter()
    require(sys.argv[1]in("build","check"),"explicit action")
    create=sys.argv[1]=="build"
    pins=json.loads(read(HOME/"Figures.json",original))["outputs"]
    first=read(HOME/"Annual.svg",pins["Annual.svg"]).decode()
    read(HOME/"Payments.svg",pins["Payments.svg"])
    require(first.count('="389.23"')==2 and first.count('="393.23"')==1 and first.count('−$5k')==1,"old grid")
    changed=first.replace('="389.23"','="404.00"').replace('="393.23"','="408.00"').replace('−$5k','−$10k')
    changed=changed.replace("Adjacent years of returns share 11 of their 12 months.","Adjacent tests share 11 of their 12 months.")
    require([l for l in first.splitlines()if 'data-period' in l or 'points=' in l]==
            [l for l in changed.splitlines()if 'data-period'in l or 'points=' in l],"chart moved")
    revision=save("Starts.svg",changed.encode(),create)
    print(save("ApprovedFigures.json",dict(original=original,revision=sha(read(HOME/"labels.py")),
          issue="First visual check detected overlapping labels at minus five thousand and zero. Changed the lower label to minus ten thousand and clarified the start-date caption. No data changed.",
          outputs={"Starts.svg":revision,"Payments.svg":pins["Payments.svg"]}),create))
