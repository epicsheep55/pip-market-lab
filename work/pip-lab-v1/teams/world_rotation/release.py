"""Verify the two PIP-229 methods and their dated local evidence."""
from pathlib import Path
import datetime
import hashlib
import json
import re
import sys
from urllib.parse import unquote

ROOT=Path(__file__).resolve().parent
ARTIFACTS=('Plan.md','rule.py','Method.json','test_rule.py','Checked.json','Tests.md',
           'release.py','independent/Seal.json','independent/seal.py','independent/rule.py',
           'independent/check.py','independent/Agreement.json','independent/Challenge.json',
           'independent/Review.md','independent/turnover.py','independent/Turnover.json')
PINS={
    "Method.json":"75845214b81284304e967bfa0ad3f8254c2b7d12860e6d067c328844abd48f84",
    "Checked.json":"e902047e478fa1aefdfded844c00cb79bfad62fa1258532c905da0d77596adba",
    "independent/Seal.json":"7f839b4ad674ab26dec60e24061163e62e6d6c3e63db775e3b4916d47fde7996",
    "independent/Agreement.json":"7f64debbc7db86b578d71d24cf755e468671140e3d125f6197489fb8baa86e18",
    "independent/Turnover.json":"4f98328b4ad1af8d9ebb534062f8e60d557df27259dd58969d9e7a9af5d6ca14",
    "independent/Review.md":"22fdd136c6dfbe533c802742d9928543c33b070213f6bebc4aadc08c57dfd23e"
}


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read(name):
    return json.loads((ROOT/name).read_bytes())


def verify():
    out=ROOT/'Release.json'
    hashes={f:digest(ROOT/f) for f in ARTIFACTS}
    assert all(hashes[f]==s for f,s in PINS.items())
    for name,field in [('Method.json','inputs'),('independent/Seal.json','files')]:
        for f,h in read(name)[field].items():
            assert h==digest((ROOT/name).parent/f)
    lead=read('Checked.json')['synthetic']
    replica=read('independent/Agreement.json')
    assert lead['total_cases']==sum(lead['tests'].values())==1273
    assert lead['tests']['invalid']==817
    assert lead['successive_two_sided_target_change_bp']==[16000]*11
    assert replica['decisions_per_reader']==4875 and replica['invalid']==816 and not replica['errors']
    assert read('independent/Turnover.json')['market_rows']==0
    assert len(read('independent/Turnover.json')['scenarios'])==3
    links=0
    for f in ARTIFACTS:
        if f.endswith('.md'):
            for href in re.findall(r'\]\(([^)]+)\)',(ROOT/f).read_text(encoding='utf8')):
                if href.startswith('https://'):
                    continue
                dest=((ROOT/f).parent/unquote(href.split('#')[0])).resolve()
                assert dest.is_relative_to(ROOT.parents[3])
                assert dest.is_file() or (sys.argv[1:]==['record'] and dest==out)
                links+=1
    report={'name':'PIP-229','market_rows':0,'local_links':links,'files':hashes}
    if sys.argv[1:]==['record']:
        with out.open('xb') as w:
            w.write((json.dumps({'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                 'content':report},sort_keys=True,indent=2)+'\n').encode())
    else:
        assert sys.argv[1:]==[]
    assert read('Release.json')['content']==report
    print("PIP-229",len(hashes),"files",links,"links",digest(out))


if __name__=='__main__':
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError("Requires Python 3.12 with -B -I -S")
    verify()
