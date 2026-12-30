from paths import *
def examine(pin):
    src,quality=tape(pin)
    print('time cells',len(src)*288,'inactive',sum(r['inactive']for r in quality),flush=True)
    seq=[day(i,src)for i in range(N)]
    calc=report(seq)
    machine=mc(src)
    verify(pin)
    print('rows',seal(HOME/'Windows.json',seq))
    out=dict(source=pin,tape=auth(HOME/'Windows.json'),metrics=calc,skill=machine,quality=quality)
    print('results',seal(HOME/'Results.json',out),calc['checks'],flush=True)
    for spec in calc['groups']:
        def cents(d):return round(float(F(d))/1e15,5)if d is not None else 'unknown'
        def view(name):
            a=spec['plain'][name]
            return [a['n'],a['long']['positive'],cents(a['short']['mean']),cents(a['long']['mean']),a['long']['over'],a['possible']]
        print(spec['bps'],spec['fee'],view('all'),view('rising'),view('falling'))
    print('timemachine',machine)
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif len(sys.argv)==2:examine(sys.argv[1])
    else:raise SystemExit(2)
