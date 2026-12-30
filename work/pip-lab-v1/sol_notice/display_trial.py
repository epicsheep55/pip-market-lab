"""Second exercise. Preserve the initial failure. Add six literal display phrases only."""
from pathlib import Path
import json,ast,difflib
from copy_trial import H,TRIAL,read,save,sha,check,replace,RUNNER,write
PIN='40876a584c777e531ff35e515cb0a15b50ed8c0f4b13002769776f27dba26622'
NOTE='dashboard/execution_notes.py'
SESSION='live/session.py'
def main():
    write()
    ref=json.loads(read(H/'Trial.json',PIN))
    old={k:read(TRIAL/k,h)for k,h in ref.items()}
    raw=old.copy()
    fn=H/'v2'
    before=b'The trial used less SOL than the expected fees and deposits'
    after=b'Trial SOL ended above the estimate despite the same starting balance'
    raw[SESSION]=replace(raw[SESSION],before,after)
    title=replace(read(H/'messages.inc'),before,after)
    labels=ast.literal_eval('{'+title.decode()+'}')
    check(len(labels)==6 and len(set(labels.values()))==6)
    mark=b'        "The unsigned swap could not be verified",'
    items=''.join('        '+json.dumps(m)+',\n'for m in labels.values()).encode()
    raw[NOTE]=replace(raw[NOTE],mark,items+mark)
    delta=[]
    for k,body in raw.items():
        if body!=old[k]:
            check(k in (NOTE,SESSION));compile(body,k,'exec')
            delta+=difflib.unified_diff(old[k].decode().splitlines(True),body.decode().splitlines(True),'a/'+k,'b/'+k)
        save(fn/'scratch'/k,body)
    save(fn/'offline.py',read(H/'offline.py',RUNNER))
    table=(json.dumps({k:sha(b)for k,b in raw.items()},sort_keys=True,indent=2)+'\n').encode()
    patch=''.join(delta).encode()
    save(fn/'Trial.json',table);save(fn/'Since-initial.diff',patch)
    save(fn/'Study.json',(json.dumps(dict(source=PIN,source_script=sha(read(H/'display_trial.py')),patch=sha(patch),manifest=sha(table)),indent=2,sort_keys=True)+'\n').encode())
    print(sha(table),sha(patch))
if __name__=='__main__':main()
