"""PIP-296. Read a generated artifact without importing or running its code."""
import base64
import csv
import hashlib
import io
import json
import re
import sys
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from statistics import median
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ROOT = LAB.parents[1]
files = {}


def require(test, *why):
    if not test:
        raise ValueError(why)


def read(path):
    source = (LAB / path).resolve()
    require(source.is_relative_to(ROOT), 'outside project', path)
    buf = source.read_bytes()
    files[source.relative_to(ROOT).as_posix()] = hashlib.sha256(buf).hexdigest()
    return buf.decode('utf-8-sig')


def rows(path):
    return list(csv.DictReader(io.StringIO(read(path))))


def data(path):
    return json.loads(read(path), parse_float=D)


def money(n):
    return int((D(n) * 100).quantize(D(1), rounding=ROUND_HALF_UP))


def dollars(n):
    return int(D(n).quantize(D(1), rounding=ROUND_HALF_UP))


def calendar(i):
    return f'{2016+i//12}-{i%12+1:02d}'


def stocks(h):
    official = rows('one_day/Accounts.csv')
    ledger = rows('one_day/Months.csv')
    other = rows('teams/one_day_check/Accounts.csv')
    independent = rows('teams/one_day_check/Months.csv')
    names = {'screen', 'dilute', 'original', 'qqq', 'cash'}
    require(set(h)=={name+'_'+cost for name in names for cost in ['standard','stress']}, 'stock coverage')
    def group(source, key, span=None):
        out = [r for r in source if r['strategy']+'_'+r['cost']==key and
               (span is None or int(r['months'])==span)]
        return sorted(out, key=lambda r:r.get('month',r.get('start')))
    report = {}
    for key, view in h.items():
        result = {}
        for n in [12,16]:
            primary, independent_accounts = (group(source,key,n) for source in [official,other])
            for source in [primary,independent_accounts]:
                require([(row['start'],row['end']) for row in source] ==
                        [(calendar(i),calendar(i+n-1)) for i in range(127-n)], key,n,'dates')
                require([money(r['cash']) for r in source]==view[str(n)],key,n,'cash')
            raw = [D(r['cash']) for r in independent_accounts]
            ui = [D(z)/100 for z in view[str(n)]]
            goal = 40000+4000*n
            def summary(xs):
                return [dollars(min(xs)),dollars(median(xs)),dollars(max(xs)),
                        dollars(goal-median(xs)),sum(x>=goal for x in xs),sum(x<40000 for x in xs)]
            require(summary(raw)==summary(ui),key,n,'visible rounding')
            result[str(n)] = summary(raw)
        for source in [ledger,independent]:
            monthly = group(source,key)
            require([r['month'] for r in monthly] == [calendar(i) for i in range(126)],key,'months')
            require([money(r['opening']) for r in monthly]==[4000000]+view['126'][:-1],key,'opening')
            require([money(r['closing']) for r in monthly]==view['126'],key,'closing')
            net = [D(r['net']) for r in monthly]
            worst = min(net)
            full, = group(other,key,126)
            require(view['full']==[sum(x>=4000 for x in net),sum(x<0 for x in net),
                    round(D(full['drawdown'])*100,2),calendar(net.index(worst)),money(worst)],key,'full')
            require(view['126'][-1]==money(full['cash']),key,'final sale')
            require(dollars((D(full['cash'])-40000)/126) ==
                    dollars((D(view['126'][-1])/100-40000)/126),key,'monthly growth')
        result['126'] = [view['126'][-1],*view['full']]
        report[key] = result
    picks = rows('teams/one_day_check/Signals.csv')
    shared = kept = 0
    for year in range(2016,2027):
        ordered = sorted([r for r in picks if int(r['year'])==year],key=lambda r:int(r['rank_before']))
        active = {r['ticker'] for r in ordered if int(r['keep'])}
        kept += len(active)
        shared += len(active.intersection(r['ticker'] for r in ordered[:len(active)]))
    require((len(picks),kept,shared)==(55,31,30),'leader overlap')
    pilots = rows('teams/one_day_check/Pilot.csv')
    require(len(pilots)==18 and all(money(r['cash'])==800 and not int(r['buys']) for r in pilots),'pilot')
    return report


def service(w):
    tests = {'base':'standard','unpaid':'one_unpaid','half':'half','slow':'slow',
             'late':'delay','joint':'joint','idle':'idle','empty':'no_inquiries'}
    ref = data('teams/work_awarded/independent/Cases.json')
    ledger = rows('teams/work_awarded/independent/Monthly.csv')
    original = data('teams/work_awarded/Results.json')
    originals = {f"{r['price']}_{r['requested']}_{r['test']}":r for r in original}
    require(len(w)==len(originals)==182 and set(w)==set(originals),'work keys')
    month_lookup = {}
    for r in ledger:
        month_lookup[(int(r['price']),int(r['wins']),r['risk'],int(r['month']))] = r
    count = set()
    passes = []
    for r in ref:
        price,jobs,risk = r['price'],r['wins'],r['risk']
        key = {'idle':'0_0_idle','empty':'500_0_no_inquiries'}.get(risk,f'{price}_{jobs}_{tests[risk]}')
        if key in count:
            continue
        count.add(key)
        view = w[key]
        y = r['y1']
        for label,actual in view.items():
            if label!='months':
                require(actual==originals[key][label],key,label,'operator amount')
        target = {'year_gross':y['paid']*price,'orders':y['starts'],'year_hours':y['hours'],
                  'collected':y['paid'],'peak_hours':r['max_h'],'within_time':r['fits'],
                  'year_hits':r['first_profit']['hits'],'year_losses':r['first_profit']['losses']}
        for label,value in target.items():
            require(view[label]==value,key,label,'independent counts')
        amount = {'year_cash':y['cash_cents'],'year_net':y['profit_cents'],'year_costs':y['expenses_cents'],
                  'year_receipts':y['receipts_cents'],'later_each':r['later_cents']//4,
                  'outstanding12':y['pending_cents'],'float16':r['cash_needed_cents']}
        for label,value in amount.items():
            require(money(view[label])==value,key,label,'independent cents')
        months = [month_lookup[(price,jobs,risk,i)] for i in range(1,13)]
        computed = [[int(m['cash_cents']),int(m['profit_cents'])] for m in months]
        require([[money(a),money(b)] for a,b in view['months']]==computed,key,'chart')
        require(money(view['year_net'])==money(view['year_cash'])-4000*view['year_hours'],key,'time')
        require(money(view['year_receipts'])==money(view['year_gross'])*98//125,key,'deductions')
        if view['year_net']>=48000 and view['within_time']:
            passes.append(key)
    require(count==set(w) and passes==['1250_8_standard'],'service coverage or pass count')
    good = w[passes[0]]
    charge = D('1250')*D('0.80')*D('0.98')
    require(good['year_net']-10*charge==w['1250_8_one_unpaid']['year_net'],'batch payments')
    return {'cases':len(w),'first_year_months':12*len(w),'passes':passes,
            'one_receipt_lost':good['year_net']-charge,'two_receipts_lost':good['year_net']-2*charge,
            'one_lost_per_maturing_batch':good['year_net']-10*charge,
            'extra_minutes_allowed_per_job':round((good['year_net']-48000)*D(60)/40/good['orders'],3)}


def funds(b):
    ref = data('teams/actual_funds/independent/Audit.json')
    extra = data('teams/actual_funds/independent/Further.json')
    require({r['paid'] for r in extra['rounding'] if r['all_match']}=={16,17},'rounding')
    early = data('teams/actual_funds/Results.json')['outcomes']
    late = data('teams/actual_funds/late_start/Results.json')
    require(set(b)=={f+'_'+c for f in ['SPMO','MTUM','IVV'] for c in ['base','stress']},'fund coverage')
    report = {}
    for k,a in b.items():
        fund,charge = k.split('_')
        retained = ref[charge]['retained'][fund]
        original = early[charge][fund]['spending']
        short = ref[charge]['reserves'][fund]
        long = extra[charge]['late'][fund]
        require(a['series']==short['installments']==original['funded_by_year'],k,'payments')
        require(len(a['series'])==5 and all(0<=n<=12 for n in a['series']),k,'payment range')
        require(sum(a['series'])*4000==short['withdrawn']==original['paid'],k,'spending')
        require((a['first'],a['keep'])==(retained['first'],retained['at_120']),k,'growth')
        require((a['start'],a['total'],a['low'])==
                (short['savings'],short['ending'],short['minimum_remaining']),k,'reserve')
        if 'depleted_savings' in a:
            require(a['change']==short['change_from_savings']==-a['depleted_savings']==
                    -original['depleted_savings'],k,'reserve change')
        else:
            require(a['change']==a['total']-a['start'] and
                    abs(a['change']-short['change_from_savings'])<=D('0.01') and
                    dollars(a['change'])==dollars(short['change_from_savings']),k,'early reserve rounding')
        require(abs(a['change']-(a['total']-a['start']))<=D('0.01'),k,'rounded endpoints')
        require(abs(a['change']+short['withdrawn']-short['spending_period_gain'])<=D('0.01'),k,'earned')
        delay = a['delay']
        for target,expected in [('before','opening'),('change','versus_opening'),('total','june_wealth'),
                                ('low','nport_min_wealth'),('cash_left','cash_left')]:
            require(delay[target]==long[expected]==late[charge][fund][target],k,target)
        require(delay['before']==a['keep'] and delay['low']<delay['before'],k,'later')
        require(long['earmarked']==48000 and long['spent']==delay['cash_left']==24000,k,'reserve count')
        report[k]=[sum(a['series']),money(short['withdrawn']),money(short['spending_period_gain']),
                   money(a['change']-short['change_from_savings']),money(long['versus_opening'])]
    return report


def artifact(title, expected):
    filename = LAB/'ideas'/f'{title}-{expected[:12]}.html'
    code = read(filename)
    receipt = data(filename.with_suffix('.json'))
    require(receipt['content']==expected==files[filename.relative_to(ROOT).as_posix()],title,'receipt')
    require(receipt['target']=='Brief.html',title,'target')
    stale = []
    for local, recorded in receipt['inputs'].items():
        source = (ROOT/local).resolve()
        require(source.is_relative_to(ROOT),local,'scope')
        if hashlib.sha256(source.read_bytes()).hexdigest()!=recorded:
            stale.append(local)
    script, = re.findall(r'<script>(.*?)</script>',code,re.DOTALL)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    require("script-src 'sha256-"+digest+"'" in code and "default-src 'none'" in code and
            "form-action 'none'" in code and '<form' not in code,title,'script and content controls')
    target = filename.parent if title=='Draft' else ROOT/'outputs/Pip-Strategies'
    links = set()
    ids = re.findall(r'\bid="([^"]+)"',code.split('<script>')[0])
    require(len(ids)==len(set(ids)),title,'unique identifiers')
    for href in re.findall(r'href="([^"]+)"',code.split('<script>')[0]):
        parts = urlsplit(href)
        require(not parts.scheme and not parts.netloc,title,href)
        if parts.path:
            addr = (target/unquote(parts.path)).resolve()
            require(addr.is_relative_to(ROOT) and addr.is_file(),title,'local file',href)
            links.add(addr.relative_to(ROOT).as_posix())
        else:
            require(parts.fragment in ids,title,'anchor',href)
    require(links==set(receipt['links']),title,'link inventory')
    require(sorted(re.findall(r'data-kind="(.*?)"',code))==['hold']*3+['stop']*3+['test']*3,'proposals')
    content = json.JSONDecoder(parse_float=D).raw_decode(script.split('const dataset=',1)[1])[0]
    return content, {'artifact':expected,'script':digest,'inputs':len(receipt['inputs']),
                     'subsequent_input_edits':stale,'unique_file_links':len(links)}


def rejected(fn, sample, error):
    try:
        fn(sample)
    except ValueError as exc:
        require(error in str(exc),'unexpected error',exc)
        return error
    raise ValueError('missed '+error)


def main():
    require(sys.version_info[:2]==(3,12),'Python 3.12 needed')
    draft_id, delivery_id = sys.argv[1:]
    require(all(re.fullmatch('[0-9a-f]{64}',x) for x in [draft_id,delivery_id]),'supply two hashes')
    draft, preview = artifact('Draft',draft_id)
    delivery, published = artifact('Delivery',delivery_id)
    require(draft==delivery and preview['script']==published['script'],'draft vs delivery')
    require(preview['subsequent_input_edits']==published['subsequent_input_edits'],'receipt mismatch')
    report = {'draft':preview,'delivery':published,'stocks':stocks(draft['hist']),'funds':funds(draft['bills']),
              'service':service(draft['work'])}
    # Only the parsed copies are touched by these adverse checks.
    delivery['hist']['screen_standard']['126'].pop()
    delivery['bills']['MTUM_base']['series'][-1]-=1
    delivery['work']['1250_8_standard']['months'][2][1]+=D('0.01')
    report['rejected_mutations'] = [rejected(stocks,delivery['hist'],'opening'),
                                   rejected(funds,delivery['bills'],'payments'),
                                   rejected(service,delivery['work'],'chart')]
    report['sources'] = files
    report['audit_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    print(json.dumps(report,indent=2,sort_keys=True,default=str))


if __name__=='__main__':
    main()
