"""PIP-25 independent recovery boundaries on a seven-receipt synthetic board."""
from regression import *

def at_validation(which):
    return """import board_io as z, update_board as u
def callback():
    u.check()
    (z.ROOT/'@@target@@').write_bytes(b'changed during validation')
z.settle(u.prepare,callback)
""".replace('@@target@@',which)

def target_change(r,where,mode):
    p={'legacy':r/OPS/'proof-v1.json','format2':tx(r)/'applied-0007.json','pending':tx(r)/'pending.json'}[where]
    raw=p.read_bytes()
    doc=json.loads(raw)
    if mode=='missing':
        doc['proof']={}
    elif mode=='extra':
        doc['proof']['other.json']=sha(PROOF)
    else:
        raise ValueError(mode)
    p.write_bytes((json.dumps(doc,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+'\n').encode('ascii'))
    return p,raw

def main():
    prior={p.relative_to(HERE.parent).as_posix():sha(p.read_bytes()) for d in (HERE.parent,HERE.parent/'retest') for p in d.iterdir() if p.is_file()}
    report={'time':datetime.now(UTC).isoformat(),'cases':{},'scope':'Synthetic 6 legacy plus 1 current receipt, decision 8 interrupted between files.'}
    with TemporaryDirectory(dir=HERE,prefix='p25-') as directory:
        root=Path(directory).resolve()
        verify_root(root)
        assert root.parent==HERE
        src=root/'s'
        setup(src)
        report['source']={n:sha((src/OPS/n).read_bytes()) for n in SCRIPTS}
        (src/'other.json').write_bytes(PROOF)
        assert apply(src)['ok']
        assert status(src)['ok']
        change(src,8)
        initial=current(src)
        before_receipts=files(src)
        assert before_receipts['applied']==7
        result=run(src,inline=HALF.replace('decision-007.json','decision-008.json'))
        partial=current(src)
        assert not result['ok'] and files(src)['pending']
        assert partial[0]==initial[0] and partial[1]!=initial[1]
        after=json.loads((tx(src)/'pending.json').read_bytes())['after']
        def clone(name):
            target=root/name
            verify_root(target)
            assert not target.exists() and target.parent==root
            shutil.copytree(src,target)
            assert current(target)==partial and files(target)['pending']
            return target
        for where in ('legacy','format2','pending'):
            for mode in ('missing','extra'):
                name=where+'_'+mode
                r=clone(name)
                p,original=target_change(r,where,mode)
                bad=resolve(r,'finish')
                retained=current(r)==partial and files(r)['applied']==7 and files(r)['pending']
                p.write_bytes(original)
                good=resolve(r,'finish')
                complete=(hashes(r)==after and files(r)['applied']==8 and not files(r)['pending'] and status(r)['ok'])
                passed=not bad['ok'] and retained and good['ok'] and complete
                report['cases'][name]={'error':bad['tail'],'unchanged_pending':retained,'after_repair_fully_applied':complete,'pass':passed}
        for where,target in [('legacy','proof.json'),('format2','proof7.json'),('pending','proof8.json')]:
            for recovery in ('finish','cancel'):
                name=where+'_validation_'+recovery
                r=clone(name)
                failed=run(r,inline=at_validation(target))
                retained=files(r)['pending'] and files(r)['applied']==7 and hashes(r)==after
                changed=(r/target).read_bytes()==b'changed during validation'
                if recovery=='finish':
                    (r/target).write_bytes(PROOF)
                    action=resolve(r,'finish')
                    expected=after
                else:
                    action=resolve(r,'cancel')
                    (r/target).write_bytes(PROOF)
                    expected=[sha(b) for b in initial]
                ok=(hashes(r)==expected and files(r)['applied']==(7 if recovery=='cancel' else 8) and not files(r)['pending'] and status(r)['ok'])
                passed=changed and not failed['ok'] and retained and ok
                report['cases'][name]={'error':failed['tail'],'pending_before_recovery':retained,'action':action,'restored_and_verified':ok,'pass':passed}
        report['source_unchanged']=all(sha((SOURCE/k).read_bytes())==v for k,v in report['source'].items())
        verify_root(root)
    report['cleanup']=not root.exists()
    report['prior_evidence_unchanged']=all(sha((HERE.parent/k).read_bytes())==h for k,h in prior.items())
    report['passed']=sum(x['pass'] for x in report['cases'].values())
    report['ok']=report['passed']==len(report['cases'])==12 and all(report[x] for x in ('source_unchanged','cleanup','prior_evidence_unchanged'))
    (HERE/'focused.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    print(json.dumps(report,indent=2))
    if not report['ok']: raise SystemExit(1)
if __name__=='__main__':
    main()

