"""Analytic appendix, separate from the original score."""
import csv,io,sys
from pathlib import Path
from fractions import Fraction as Q
from decimal import Decimal as D,localcontext
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bind import output,verified

def dn(x):
    return D(x.numerator)/x.denominator

def main(pin):
    verified('ExtensionFreeze.json',pin)
    buf=io.StringIO(newline='')
    rows=csv.writer(buf,lineterminator='\n')
    rows.writerow(['unique','false_positive_rate','cost_bp','expected_true','expected_false','precision','any_flag','net_bp_if_acting','net_bp_across_decisions'])
    prevalence=Q(1,1000)
    sensitivity=Q(9,10)
    joint=prevalence*sensitivity
    limit=joint/(1-prevalence)
    print('break-even false-positive rate at 40 bp',limit)
    with localcontext() as c:
        c.prec=85
        for n in (1000,10000):
            for false in (Q(0),Q(1,10000),Q(1,1000),Q(1,100)):
                fp=(1-prevalence)*false
                prob=joint+fp
                pos=joint/prob
                q=dn(1-prob)
                seen=1-q**n
                remaining=D(1)
                base=D(0)
                for _ in range(n):
                    base+=remaining
                    remaining*=q
                if abs(dn(prob)*base-seen)>D('1e-50'):
                    raise ValueError('any positive')
                for charge in (40,100):
                    net=80*pos-charge
                    ex=dn(net)*seen
                    direct=base*dn(joint*(80-charge)-fp*charge)
                    if abs(ex-direct)>D('1e-50') or (net>0)!=(charge==40 and false<limit):
                        raise ValueError('net checks')
                    rows.writerow((n,dn(false),charge)+tuple(format(x,'.18f') for x in (dn(joint*n),dn(fp*n),dn(pos),seen,dn(net),ex)))
    verified('ExtensionFreeze.json',pin)
    output('TagPrecision.csv',buf.getvalue().encode('ascii'))

if __name__=='__main__':main(sys.argv[1])
