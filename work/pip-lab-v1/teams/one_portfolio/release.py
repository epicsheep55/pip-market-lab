"""Check frozen PIP-240 results, article tables and both local implementations."""
import sys, subprocess, json, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, unquote
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_roll import (HERE, REVIEW, SUMMARY, PRIMARY, SECOND, SCORE, OTHER, CALENDAR, D,
                          get, table, index, read, check, sha, same, FOLDER)
from study import ALLOWED, encode
from model import KEY
from summary import CHECKED

DAILY = '6650a80b616f51f5eaf37e93c8ec832e966cdd68b6f1100c243b66e021311117'
OTHER_DAILY = '623fbd025a9d84f21ea2db567d06e3a316d1d01e78689635cca5911d6f746f97'
INTERVALS = '4693254ba726eeb1eea070f4976cc8e491ae21233de6362326430a4cffb2abc7'
ANNUAL = '53820afc9a1714faf6932407080461f20599a7696730b4f0a9ce39e50b3db0f8'
VERIFIED = '00537a198030f4601f2d0dea2bba2312c314c789d8ed96fb2f93fe2f08441d55'
RELEASE = HERE/'Release.json'

def snapshot():
    data = {}
    for f in HERE.rglob('*'):
        if not f.is_file() or f==RELEASE: continue
        check(f.suffix in ('.md','.py','.json','.csv'), 'Unexpected file '+f.name)
        data[f.relative_to(HERE).as_posix()] = sha(read(f))
    return data

def links(files):
    count = 0
    for name in files:
        if not name.endswith('.md'): continue
        f = HERE/name
        for anchor in re.findall(r'\]\(([^)\r\n]+)\)',read(f).decode('utf-8')):
            u = urlsplit(anchor)
            check(not u.scheme and not u.netloc and not u.query, 'Local files only')
            target = (f.parent/unquote(u.path)).resolve()
            check(target.is_relative_to(HERE.parents[3]) and (target==RELEASE or target.exists()), 'Missing '+anchor)
            count += 1
    return count

def check_article(summary, days, totals, windows):
    article = read(HERE/'README.md').decode('utf-8')
    review = read(REVIEW/'Review.md').decode('utf-8')
    def numbers(text, prefix, position, expected):
        rows = [x for x in text.splitlines() if x.startswith('| '+prefix+' |')]
        line = rows[position].split('|')[2+prefix.count('|'):-1]
        check(len(line)==len(expected), 'Article width '+prefix)
        for n,(cell,value) in enumerate(zip(line,expected,strict=True)):
            token = cell.strip().replace('−','-').replace(',','').replace('$','').replace('%','')
            if '%' in cell: value = D(value)*100
            places = 2 if '.' in token else 0
            check(D(token)==round(D(value),places),f'{prefix} {position} cell {n} has {token} vs {value}')
        return len(line)
    count = 0
    for label,p in [('Fixed mix','Mix'),('Conditional mix','Gate'),('SPY alone','Index'),('Cash','Cash')]:
        keep = ('Long',p,'Base','Keep')
        draw = ('Long',p,'Base','Draw')
        s, d, k, a = summary[keep],summary[draw],days[keep],days[draw]
        count += numbers(article,label,0,[s['cash'],s['mean'],s['q4net'],s['losses'],s['worst'],
                                            k['drawdown'],summary['Long',p,'Stress','Keep']['cash']])
        if p!='Cash':
            t = totals[p,'Base','Keep']
            count += numbers(article,label,1,[t[f] for f in ('fresh_hits','continuing_hits','fresh_losses',
                                                              'fresh_worst','fresh_median','fresh_best')])
            peer = {'Index':'SPY','Gate':'Gate','Mix':'Fixed mix'}[p]
            count += numbers(review,peer,0,[s['cash'],s['q4net'],d['cash'],a['dated_paid'],a['dated_full'],a['terminal_undated']])
            count += numbers(review,peer+', Keep',0,[k['monthly_drawdown'],k['drawdown']])
        count += numbers(article,label,-1,[a['dated_paid'],a['terminal_undated'],d['paid'],a['dated_full'],d['cash'],d['net']])
    a = days['Long','Mix','Base','Draw']
    count += numbers(review,'Fixed mix, Draw',0,[a['monthly_drawdown'],a['drawdown']])
    for start,short,long,end in [('2020-04','Apr 2020','April 2020','Mar 2021'),('2020-05','May 2020','May 2020','Apr 2021'),
                                 ('2020-11','Nov 2020','November 2020','Oct 2021'),('2023-12','Dec 2023','December 2023','Nov 2024')]:
        w = windows[start,'Mix','Base','Keep']
        vals = [w['continuing_start'],w['continuing_net'],w['fresh_net']]
        count += numbers(article,short+' | '+end,0,vals)
        count += numbers(review,long,0,vals)
    later = [r for (start,p,c,m),r in windows.items() if p=='Mix' and c=='Base' and m=='Keep' and start>='2021-01']
    check(len(later)==55 and not any(int(r['meets']) for r in later) and
          round(max(D(r['fresh_net']) for r in later),2)==D('21539.12'), 'Later starts')
    ahead = sum(D(w['fresh_net'])>D(windows[start,'Index',c,m]['fresh_net']) for (start,p,c,m),w in windows.items()
                if p=='Mix' and c=='Base' and m=='Keep')
    check(ahead==44 and all(int(t['all_twelve_paid'])==0 for t in totals.values()), 'Baseline or all payments')
    check(not any(int(w['refused']) for w in windows.values()) and not any(int(v['refused']) for v in summary.values()), 'Buy checks')
    return count

def audit():
    score = get(HERE,'Score.json',SCORE)
    primary = get(FOLDER,'Receipt.json',PRIMARY)
    other = get(REVIEW,'Receipt.json',OTHER)
    second = get(REVIEW/'rolling','Receipt.json',SECOND)
    basic = get(HERE,'Agreement.json',CHECKED)
    review = get(REVIEW,'Verified.json',VERIFIED)
    roll = get(FOLDER,'Agreement.json',ANNUAL)
    intervals = get(REVIEW,'Intervals.json',INTERVALS)
    summed = get(HERE,'Summary.json',SUMMARY)
    daily, independent = get(HERE,'Daily.json',DAILY),get(REVIEW,'Daily.json',OTHER_DAILY)
    check(daily['method']==independent['method'] and independent['previous']==VERIFIED,'Method changed')
    check(daily['calendar']==independent['calendar']==CALENDAR, 'Calendar')
    check(not other['errors'] and not second['errors'] and primary['source']==score['source'], 'Missing prices')
    check(intervals['verified']==VERIFIED and intervals['agreement']==ANNUAL, 'Interval checks')
    for f in ('Months.csv','Orders.csv'):
        for record,case in [(basic,'original'),(roll,'fresh')]:
            pair = review['checks'][case][f]
            check(record[f]['matched_fields']==pair['exact_numeric_or_text_fields'] and record[f]['matched_rows']==pair['rows']
                  and not record[f]['differences'] and D(record[f]['max_dollar_difference'])==0, 'Ledger difference')
    full = index(table(HERE,'Daily.csv',daily['files']['Daily.csv']),KEY)
    peer = index(table(REVIEW,'Daily.csv',independent['results']),KEY)
    check(full.keys()==peer.keys() and len(full)==28,'Daily coverage')
    matches = sum(same(full[k],row,list(row)) for k,row in peer.items())
    check(matches==504 and daily['daily_marks']==independent['dates_checked']==66444,'Daily comparison')
    summary = index(table(HERE,'Summary.csv',summed['files']['Summary.csv']),KEY)
    annual = index(table(FOLDER,'Comparison.csv',roll['files']['Comparison.csv']),['start',*KEY[1:]])
    totals = index(table(FOLDER,'Totals.csv',roll['files']['Totals.csv']),KEY[1:])
    check(len(annual)==804 and len(summary)==252 and len(totals)==12,'Account count')
    cells = check_article(summary,full,totals,annual)
    payments = table(HERE,'Payments.csv',daily['files']['Payments.csv'])
    mix = [r for r in payments if r['policy']=='Mix' and r['cost']=='Base' and r['mode']=='Draw']
    check(len(mix)==78 and sum(r['limit']=='realized' for r in mix)==74 and
          max(D(r['payment']) for r in mix[:-1])==3961 and D(mix[-1]['payment'])==4000,'Payment limits')
    check(round(sum(D(r['payment']) for r in mix[:12]),2)==8867 and mix[11]['check_day']=='2021-01-08' and
          D(mix[11]['payment'])==D('2572.42'), 'First year timing')
    original_fields = sum(basic[f]['matched_fields'] for f in ('Months.csv','Orders.csv'))
    return dict(original_cases=len(summary),fresh_cases=len(annual),duplicated_january_cases=roll['Months.csv']['jan_cases'],
                fields_original=original_fields,fields_fresh=roll['fields'],fields_all=original_fields+roll['fields'],
                monthly_rows=primary['months']+score['months'],order_rows=primary['orders']+score['events'],
                summary_fields=summed['matched'],comparison_fields=intervals['comparison_fields'],
                total_fields=intervals['summary_fields'],daily_fields=matches,daily_marks=daily['daily_marks'],
                table_cells=cells,unpriced_sales=0,discrepancies=0)

def commands():
    score = get(HERE,'Score.json',SCORE)
    primary = get(FOLDER,'Receipt.json',PRIMARY)
    second = get(REVIEW/'rolling','Receipt.json',SECOND)
    return [
        ['study.py','score',score['lead'],'Seal.json',score['independent_hash']],
        ['independent/audit.py','release',ALLOWED,score['independent_hash'],'repeat'],
        ['agreement.py'],['independent/cross.py','verify'],['summary.py'],['independent/timing.py','verify'],
        ['roll.py','score',primary['seal']],['independent/rolling/fresh.py',second['fresh_seal'],'check'],
        ['compare_roll.py'],['independent/cash_check.py','check'],['independent/intervals.py','check'],
        ['daily.py'],['independent/daily_check.py','check']]

def replay(args):
    p = subprocess.run([sys.executable,'-B','-I','-S',*args],cwd=HERE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    check(p.returncode==0, args[0]+' '+p.stderr.decode('utf-8',errors='replace'))
    return args[0]

def main(mode):
    data = snapshot()
    if mode=='build': check(not RELEASE.exists(),'Release already exists')
    else: check(data==json.loads(read(RELEASE))['files'],'Changed files')
    results = audit()
    commands_used = commands()
    if mode!='check':
        with ThreadPoolExecutor(max_workers=4) as pool:
            ran = list(pool.map(replay,commands_used))
        check(ran==[v[0] for v in commands_used] and data==snapshot() and results==audit(),'After replay')
    record = dict(study='PIP-240',date_utc='2026-12-28',operator='mixed_release',reviewer='duration_check',
        result='Failed income objective. Research only. No trades or account access.',files=data,
        original=SCORE,fresh=PRIMARY,independent=VERIFIED,local_links=links(data),evidence=results,
        verification=commands_used,tests={'primary':16,'independent':18},python='3.12 -B -I -S')
    body = encode(record)
    if mode=='build':
        with RELEASE.open('xb') as f: f.write(body)
    check(read(RELEASE)==body,'Release changed')
    print('PIP-240',mode,'files',len(data),'links',record['local_links'],'table cells',results['table_cells'],
          'ledger fields',results['fields_all'],'digest',sha(body))

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, 'Python 3.12 -I -B -S')
    check(sys.argv[1:] in (['build'],['check'],['verify']), 'build | check | verify')
    main(sys.argv[1])
