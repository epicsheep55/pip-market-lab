"""Cross-check the original with integer cents and price the additional treaty branch."""
from pathlib import Path
import json
import hashlib
from decimal import Decimal
import argparse

folder = Path(__file__).resolve().parent
main = folder.parent/'Summary.json'
source = json.loads(main.read_text(encoding='utf-8'))['scenarios']
supplement = {}
for key, amount, reference, fee in (
    ('priority', 99, 136, 0), ('priority_high_fee', 99, 136, 3800),
    ('later_purchase', 99, 161, 0), ('later_purchase_high_fee', 99, 161, 3800),
    ('pilot', 5, 136, 0),
):
    purchase = (reference + 1)*amount + 100
    gross = 250*amount
    withheld = (gross+3)//4
    old_cash = 175*amount - purchase - fee
    assert Decimal(source[key]['cash_change_hold_only'])*100 == old_cash
    supplement[key] = dict(purchase=purchase, processing=fee, withheld=withheld,
                           gross=gross, cash_change=gross-withheld-purchase-fee)

data = dict(unit='USD cents', rate_on_gross='0.25 conditional', cases=supplement,
            sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (Path(__file__), folder/'Scope.md', main)})
target = folder/'Result.json'
parser = argparse.ArgumentParser()
parser.add_argument('--check', action='store_true')
if parser.parse_args().check:
    if json.loads(target.read_text(encoding='utf-8')) != data:
        raise SystemExit('Supplement changed.')
    print('Checked five r1 comparisons and all five supplemental cash calculations.')
else:
    target.write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')
