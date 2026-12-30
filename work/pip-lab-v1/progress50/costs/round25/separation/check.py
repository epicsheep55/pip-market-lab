"""Synthetic micro-USDC accounting checks. Supply the simulator as check(simulate)."""


def check(simulate):
    start = 8_000_000
    principal = 500_000
    minimum = 550_000
    gain = minimum - principal
    clock = 1_700_000_000
    errors = []
    labels = set()

    def fees(**changes):
        return dict(network=0, priority=0, setup=0, other=0) | changes

    def price(value, included=False, denomination='lamports', units=5000):
        return dict(units=units, denomination=denomination, micro_usdc=value, included=included)

    def buy(**changes):
        return dict(id='b', at=clock, kind='buy', asset='SOL', units=1000,
                    principal=principal, fees=fees(), rent=0) | changes

    def sell(**changes):
        return dict(id='s', at=clock+120, kind='sell', asset='SOL', units=1000,
                    minimum=minimum, fees=fees()) | changes

    def failed(**changes):
        return dict(id='f', at=clock-1, kind='failed', side='buy', asset='SOL',
                    fees=fees(network=17)) | changes

    def run(label, events, expected=None, reject=False):
        assert label not in labels
        labels.add(label)
        try:
            result = simulate(events)
        except ValueError as error:
            if not reject:
                errors.append((label, str(error)))
            return
        if reject:
            errors.append((label, 'expected ValueError'))
            return
        differences = {k: (result.get(k, 'absent'), v) for k, v in expected.items()
                       if k not in result or result[k] != v}
        if differences:
            errors.append((label, differences))

    def closed(label, events, cost):
        run(label, events, dict(cash=start+gain-cost, fees=cost, net=gain-cost,
                                open=None, reserved=0, complete=True))

    def held(label, events, cash=start, paid=0):
        run(label, events, dict(cash=cash, fees=paid, complete=False))

    closed('zero fees', [buy(), sell()], 0)
    closed('all fee columns paid once',
           [buy(fees=fees(network=11, priority=13, setup=17, other=19)),
            sell(fees=fees(network=23, priority=29, setup=31, other=37))], 180)
    closed('same amount across components and events',
           [buy(fees=fees(network=23, priority=23)), sell(fees=fees(network=23))], 69)
    closed('priced lamports use valuation once',
           [buy(fees=fees(network=price(41))), sell(fees=fees(network=price(43)))], 84)
    closed('embedded fees on both sides',
           [buy(fees=fees(network=price(47, True))), sell(fees=fees(other=price(53, True)))], 0)
    closed('mixed embedded and explicit',
           [buy(fees=fees(network=price(59, True), priority=61)),
            sell(fees=fees(network=price(67), other=price(71, True)))], 128)
    closed('explicit micro USDC valuation',
           [buy(fees=fees(other=price(73, False, 'micro_usdc', 73))), sell()], 73)
    closed('two different failures with same charge',
           [failed(id='f1', at=clock-2), failed(id='f2'), buy(), sell()], 34)
    closed('failed sale charge and later sale charge',
           [buy(), failed(side='sell', at=clock+60), sell(fees=fees(network=17))], 34)
    held('unknown component stops first debit', [buy(fees=fees(network=5, other=None)), sell()])
    held('unknown conversion stops first debit', [buy(fees=fees(priority=price(None))), sell()])
    unmarked = price(17)
    del unmarked['included']
    held('missing inclusion holds before debit', [buy(fees=fees(network=5, priority=unmarked)), sell()])
    held('unknown inclusion holds before debit', [buy(fees=fees(network=5, priority=price(17, None))), sell()])
    held('unknown failed charge', [failed(fees=fees(network=None)), buy(), sell()])
    held('unknown sale retains only known buy debit',
         [buy(fees=fees(network=11)), sell(fees=fees(network=13, priority=None))],
         cash=start-principal-11, paid=11)
    held('hold retains previous paid failure', [failed(), buy(fees=fees(setup=None)), sell()],
         cash=start-17, paid=17)
    held('same second cannot settle', [buy(), sell(at=clock)], cash=start-principal)

    invalid = [
        ('exact failure replay', [failed(), failed()]),
        ('duplicate id across kinds', [buy(), sell(id='b')]),
        ('duplicate id across different seconds', [failed(at=clock-2), failed()]),
        ('duplicate id after unknown', [buy(fees=fees(priority=None)), sell(id='b')]),
        ('decreasing times', [failed(id='first'), failed(id='next', at=clock-2)]),
        ('decreasing after unknown', [buy(fees=fees(network=None)), sell(at=clock-1)]),
        ('negative component', [buy(fees=fees(network=-1))]),
        ('boolean component', [buy(fees=fees(priority=True))]),
        ('fractional component', [buy(fees=fees(other=1.5))]),
        ('negative conversion', [buy(fees=fees(network=price(-1)))]),
        ('negative fee units', [buy(fees=fees(network=price(10, units=-1)))]),
        ('unsupported denomination', [buy(fees=fees(network=price(10, denomination='unknown')))]),
        ('nonboolean inclusion', [buy(fees=fees(other=price(10, included=1)))]),
        ('noninteger timestamp', [buy(at=clock+0.5)]),
    ]
    for label, events in invalid:
        run(label, events, reject=True)
    assert not errors, errors
    return len(labels)
