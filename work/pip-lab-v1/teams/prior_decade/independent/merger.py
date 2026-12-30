"""A single cash and share exchange with one aggregate fractional payment."""

from dataclasses import dataclass
from fractions import Fraction as F


@dataclass(frozen=True)
class Exchange:
    deployed: F
    old_shares: F
    delivered: int
    residual: F
    cash: F
    fraction_payment: F
    sale: F
    exit_fee: F

    @property
    def gross(self):
        return self.cash + self.fraction_payment + self.sale

    @property
    def net(self):
        return self.gross - self.exit_fee


@dataclass(frozen=True)
class Merger:
    label: str
    open_price: F
    last_price: F
    cash_rate: F
    share_rate: F
    fraction_price: F

    def exchange(self, allocation, fee):
        assert self.open_price > 0 and self.share_rate > 0
        assert min(self.last_price, self.cash_rate, self.fraction_price) >= 0
        assert allocation >= 26 + 25 * fee
        old_shares = (allocation - 1) / (self.open_price * (1 + fee))
        deployed = old_shares * self.open_price
        delivered, residual = divmod(old_shares * self.share_rate, 1)
        payment_cents = (residual * self.fraction_price * 100 + F(1,2)) // 1
        sale = self.last_price * delivered
        exit_fee = 1 + sale * fee if delivered else F(0)
        return Exchange(deployed, old_shares, delivered, residual,
                        old_shares * self.cash_rate, F(payment_cents, 100),
                        sale, exit_fee)

    def proceeds(self, allocation, fee):
        if allocation < 26 + 25 * fee:
            return allocation
        return self.exchange(allocation, fee).net

    def rank_factor(self, allocation, fee):
        if allocation < 26 + 25 * fee:
            return F(1)
        ex = self.exchange(allocation, fee)
        return ex.gross / ex.deployed


def from_register(r, action):
    assert (r['signal_year'],r['rank'],r['ticker']) == ('2012','2','S')
    assert not r['percent'] and not r['cash_factor'] and r['tickets'] == '1'
    assert r['source'] and F(r['start']) == F('5.67') and F(r['end']) == F('10.75')
    assert action['cash_per_share'] == '5.647658'
    assert action['shares_per_share'] == '0.261744048'
    assert action['fraction_price'] == '7.65'
    return Merger('S', F(r['start']), F(r['end']), F(action['cash_per_share']),
                  F(action['shares_per_share']), F(action['fraction_price']))
