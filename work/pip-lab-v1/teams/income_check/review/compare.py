"""Reconcile independent evidence with the PIP-192 lead, offline only."""
from decimal import Decimal
import json
import sys
from check import HERE, digest, required, write_once


def read(file):
    return json.loads((HERE/file).read_bytes())


def main():
    required(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    for name,value in read('Receipt.json')['hashes'].items():
        required(digest(name)==value, 'independent hash '+name)
    for name,value in read('../Inputs.json')['sealed'].items():
        required(digest('../'+name)==value,'lead input hash '+name)
    checked = {}
    def same(label,ours,theirs):
        required(label not in checked and ours == theirs,label)
        checked[label] = True
    ours = read('Independent.json')
    article = read('Article.json')
    finra = read('FINRA.json')
    lead = read('../Results.json')['sealed']
    study,guide = read('../Sources.json')['sources']
    same('inputs',digest('../Inputs.json'),lead['input_hash'])
    same('study_url',article['url'],study['url'])
    same('title',article['title'],study['title'])
    same('publication',article['date_published_in_page'],study['published'])
    same('edition',article['report_year_in_article'],study['research_edition'])
    same('byline',[n.removesuffix(', CFA') for n in article['authors']],study['byline'])
    for k,other in [('annual_starting_rate_basis_points','initial_annual_basis_points'),
                    ('horizon_years','years'),('model_success_target_percent','modeled_percent_funds_remaining_probability'),
                    ('equity_weight_percent','stock_weight_percent')]:
        same(k,article['scope'][k],study['observed'][other])
    same('finra_url',finra['url'],guide['url'])
    same('finra_title',finra['title'].split(' | ')[0],guide['title'])
    same('finra_percent',ours['finra']['annualized_pct'],lead['finra_annualized_percent'])
    same('annual',ours['year_one_usd'],lead['first_year'])
    same('monthly',ours['monthly_usd'],lead['monthly'])
    same('required_monthly_percent',ours['monthly_usd']*100//8,lead['target_pct_on_eight_dollars'])
    for x,y in zip(ours['illustrations'],lead['illustrations'],strict=True):
        tag = str(x['initial_bps'])
        same('bps_'+tag,x['initial_bps'],y['basis_points'])
        same('capital_'+tag,x['rounded_usd'],y['starting_usd'])
        same('study_'+tag,x['initial_bps']==390,y['study_case'])
    for index,item in enumerate(lead['year1_at_published_rate'],1):
        annual = index*ours['illustrations'][2]['first_year_per_million']
        same('example_'+str(index),[index*1_000_000,annual,annual//12],
             [item['principal'],Decimal(item['year1']),Decimal(item['average_month'])])
    for seq,phase in zip(ours['sequences'],['gain_first','loss_first'],strict=True):
        for example,draw in [('fixed_month_end_withdrawals',ours['monthly_usd']),('no_withdrawal',0)]:
            path = lead[example][phase]
            prior=seq['start']
            for k,(theirs,mine) in enumerate(zip(path['months'],seq['months'],strict=True),1):
                pct = mine['percent']
                growth = prior*pct//100
                prior += growth-draw
                same(example+phase+str(k),[pct,draw,growth,prior],
                     [theirs['percent'],theirs['withdrawal'],Decimal(theirs['market_change']),Decimal(theirs['end'])])
            same(example+phase+'final',seq['final' if draw else 'without_withdrawals'],Decimal(path['ending']))
    z,fin = ours['real_zero'],lead['zero_real_return']
    same('full_payments',z['full_months'],fin['complete_months'])
    same('partial',z['available_in_short_month'],fin['last_partial'])
    same('gap',z['unfunded_total'],fin['gap'])
    same('complete_cost',Decimal(ours['real_zero_full']['start']),fin['required'])
    same('horizon',[30,ours['real_zero_full']['full_months']],[fin['years'],fin['months']])
    same('no_rule',False,lead['approved_rule'])
    same('no_orders',0,lead['confirmed_trades'])
    hashes={n:digest(n) for n in ['compare.py','Receipt.json','../Results.json','../Sources.json']}
    write_once('Match.json',dict(verified_checks=len(checked),names=sorted(checked),discrepancies=0,sha256=hashes))
    print(len(checked),'comparison checks passed')


if __name__=='__main__':
    main()
