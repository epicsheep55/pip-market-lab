"""Synthetic first-response counterexample. No imports, I/O, waiting or retries."""


def check():
    v4, clmm, cp = "Raydium", "Raydium CLMM", "Raydium CP"
    initial, broad = ({v4, clmm}, {v4}), ({v4, clmm, cp}, {v4, clmm, cp})
    # (bridge, PumpSwap candidate pool, quoted gross output). Every candidate
    # uses the same token and 500000 input, and every bridge is supported.
    audited = (v4, "audited", 1_000_000)
    displaced = (cp, "other", 1_010_000)
    useful = (cp, "audited", 1_000_000)

    def screen(options, filters):
        # Hypothetical provider returns only the highest output eligible route.
        permitted = [item for item in options if item[0] in filters[0]]
        if not permitted:
            return ("no route", 1, 0)
        _, pool, quoted = max(permitted, key=lambda item: item[2])
        if pool != "audited":
            # A wrong audited pool is an ordinary refusal. It cannot activate
            # the special bridge-mismatch retry even with a spare slot.
            return ("wrong pool", 1, 0)
        reverse = quoted * 9926 // 10000
        if reverse != 992600 or v4 not in filters[1]:
            raise ValueError("wrong full reverse quantity or excluded exit")
        # Fixed v4 sale from the audited pool. Price and times are invented.
        start, sell_start, finish = 0, 2100, 2400
        minimum_back = 520000 * 9926 // 10000
        if not (sell_start - start >= 2100 and finish - start <= 12000
                and finish - start < 20000 and minimum_back - 2 * 20000 >= 475000):
            raise ValueError("original example failed timing or cost checks")
        return ("paired", 2, 0)

    menu = (audited, displaced)
    normal, widened = screen(menu, initial), screen(menu, broad)
    if normal != ("paired", 2, 0) or widened != ("wrong pool", 1, 0):
        raise ValueError("displacement lost")
    if screen((useful,), initial) != ("no route", 1, 0) or screen((useful,), broad) != normal:
        raise ValueError("converse case lost")
    if screen((audited,), initial) != screen((audited,), broad):
        raise ValueError("unaffected control changed")
    return dict(losses=1, gains=1, unchanged=1, original_calls=normal[1], widened_calls=widened[1],
                alternate_calls=0, real_requests=0)


if __name__ == "__main__":
    print(check())
