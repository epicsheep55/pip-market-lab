"""Two predecessor links per original review. No sorting, filtering or scoring."""


def links(rows):
    """Use source indices. The outer evidence seal must confirm the final row."""
    if type(rows) is not list:
        raise ValueError("Expected the original list of reviews")
    exact, markets = {}, {}
    output = []
    for index, row in enumerate(rows):
        if type(row) is not dict or type(row.get("i")) is not int or row["i"] != index:
            raise ValueError("Missing, duplicated or reordered review index")
        for key in ("asset", "pool", "principal"):
            if type(row.get(key)) is not int or row[key] <= 0:
                raise ValueError("Invalid review key " + key)
        market = (row["asset"], row["pool"])
        size = row["principal"]
        track = (*market, size)
        previous = markets.get(market)
        output.append(dict(prior=exact.get(track), market_prior=previous,
                           size_switch=previous is not None and rows[previous]["principal"] != size))
        exact[track] = markets[market] = index
    return output
