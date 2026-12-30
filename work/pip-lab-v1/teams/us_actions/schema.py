from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from longer import *

PREFIX="SELECT DOLT_HASHOF('master') AS revision, "
def licence():
    require(sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated and sys.version_info[:2]==(3,12))
    require(sha(get(RAW/'license.record'))=='d7655ccbf1f96d3972ebca348b93e5dccf93d28071ee9cecdf77d9c6b0d2aeda')
    data=get(RAW/'license.json')
    require(sha(data)==unpack(get(RAW/'license.record'))['sha256'],'license received')
    rows=unpack(data)['data']['rows']
    require(sum(a==HEAD and n=='LICENSE.md' and t.startswith('Attribution-ShareAlike 4.0 International')for a,n,t in rows)==1,'license')
def metadata():
    return PREFIX+"TABLE_NAME, COLUMN_NAME, DATA_TYPE, ORDINAL_POSITION FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION"
if __name__=='__main__':
    licence()
    require(sys.argv[1:]==['columns'])
    d=read('schema',HEAD,metadata())['data']
    print(list(d),len(d['rows']))
    for k in sorted({r[1]for r in d['rows']}):
        print(k,[(x[2],x[3])for x in d['rows']if x[1]==k])
