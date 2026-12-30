"""Spot research teams, reviewed 2026-12-26.

Each known base symbol has one primary research focus, even if the project
spans several sectors. These editorial choices are specific to this spot
universe. Tickers can be reused and projects can change. An unclassified
asset may still be a meme coin or a reserve token.

The stable group is for reference only. Membership implies no guarantee of
price stability, backing or redemption. This list does not establish which
pairs are listed or eligible for trading.
"""

TEAM_IDS = (
    "majors", "networks", "scaling", "defi", "ai", "infrastructure",
    "gaming", "payments", "memes", "other", "stable",
)

TITLES = {
    "majors": "Major coins",
    "networks": "Blockchain networks",
    "scaling": "Scaling",
    "defi": "DeFi",
    "ai": "AI & compute",
    "infrastructure": "Infrastructure",
    "gaming": "Gaming",
    "payments": "Payments",
    "memes": "Memes & launches",
    "other": "Other assets",
    "stable": "Fiat & reserves",
}

MANDATES = {
    "majors": "Follow Bitcoin, Ether, Solana, XRP and BNB.",
    "networks": "Cover the native coins of blockchain networks.",
    "scaling": "Follow projects that expand blockchain capacity.",
    "defi": "Cover decentralized trading, lending and staking protocols.",
    "ai": "Follow AI projects and shared computing networks.",
    "infrastructure": "Cover data feeds, storage and tools that connect blockchains.",
    "gaming": "Follow games, virtual worlds and gaming networks.",
    "payments": "Cover digital currencies and networks built for payments.",
    "memes": "Follow meme coins and launch platforms separately from other sectors.",
    "other": "Review assets without a clear category, including possible meme coins.",
    "stable": "Track fiat, pegged assets and reserves for reference only.",
}

# Keep unit prefixes explicit. A leading number alone says nothing about
# a token's purpose, and stripping it can turn one ticker into another.
_SYMBOLS = {
    "majors": frozenset({"BTC", "ETH", "SOL", "XRP", "BNB"}),
    "networks": frozenset("""
        A ADA ALGO APT ARK ASTR ATOM AVAX BABY BERA CFX CHR CHZ CKB CORE CTK DOT DUSK
        DYM EGLD ETC FLOW FOGO FTM G GAS GNO HBAR HIVE ICP INJ IOTA KAIA KAS KAVA KSM
        LAYER LUNA LUNC MANTRA MINA MITO MON MOVE NEAR NEO NIGHT ONE ONG ONT PLUME
        POLYX QTUM ROSE RVN S SAGA SEI SOMI STEEM STRAX SUI TON TRX VET VTHO WAXP XDC
        XTZ ZIL
    """.split()),
    "scaling": frozenset("""
        ALT ARB BOBA CTSI CYBER ERA HEMI INIT IOST KAT LINEA LRC LUMIA MANTA MATIC
        MEGA METIS MNT OP POL PROM SCR SKL STRK STX TAIKO ZK
    """.split()),
    "defi": frozenset("""
        1INCH AAVE AERO AEVO ASTER AUCTION AVNT BAL BANANA BARD BEL BNT C98 CAKE CETUS
        CFG CHIP COMP COW CRV CVX DODO DOLO DYDX EDEN ENA ETHFI EUL F FF FXS GENIUS
        GMX HAEDAL HOME HYPE JOE JST JTO JUP KERNEL KMNO KNC LDO LISTA LQTY MAV ME MET
        MKR MMT MORPHO OGN ONDO OPN ORCA OSMO PENDLE QI RAY RESOLV REZ RPL RSR RUNE
        SKY SNX SOLV SPK STO SUN SUSHI SYRUP THE TREE UNI USUAL WLFI WOO XVS YB YFI
        ZRX
    """.split()),
    "ai": frozenset("""
        0G AGIX AI AIXBT AKT ALLO AWE BREV CGPT FET GLM HOLO IO IQ KAITO LA LPT MIRA
        NIL NMR OCEAN OPG PHA RENDER RNDR ROBO SAHARA SAPIEN SENT SHELL TAO VIRTUAL
        ZBT
    """.split()),
    "infrastructure": frozenset("""
        2Z ANKR API3 AR ARKM ARPA AT AXL BAND BICO BMT BTT BTTC C CC CELR COOKIE DIA
        EIGEN ENS ENSO ESP FIL FLUX GPS GRT HNT HYPER ID IOTX JASMY LINK NEWT PARTI
        PROVE PYTH QNT RED RIF RLC SC SIGN SSV STORJ SXT SYN T TFUEL THETA TIA TOWNS
        TRB UMA VANA W WAL WCT WIN WLD ZAMA ZKC ZKP ZRO
    """.split()),
    "gaming": frozenset("""
        ACE AGLD ALICE APE AXS BEAMX BIGTIME CATI ENJ GALA GMT GUN HMSTR ILV IMX MAGIC
        MANA NOT NXPC PIXEL PORTAL RONIN SAND SLP SONIC SUPER TLM XAI YGG
    """.split()),
    "payments": frozenset("""
        ACH AMP BAT BCH CELO COTI DASH DGB HUMA KITE LTC NANO PUNDIX REQ STABLE XEC
        XLM XMR XNO XPL XVG ZEC
    """.split()),
    # Dogecoin's history and Pudgy Penguins' description of PENGU
    # https://dogecoin.com/dogepedia/articles/history-of-dogecoin/
    # https://huddle.pudgypenguins.com/pengu
    "memes": frozenset("""
        1000BONK 1000CAT 1000CHEEMS 1000FLOKI 1000PEPE 1000SHIB 1MBABYDOGE ACT
        BABYDOGE BANANAS31 BOME BONK BRETT BROCCOLI714 CAT CHEEMS DOGE DOGS FARTCOIN
        FLOKI GOAT MELANIA MEME MEW MOG MOODENG MUBARAK MYRO NEIRO PENGU PEPE PNUT
        PONKE POPCAT PUMP SHIB SNEK SPX SUNDOG TOSHI TRUMP TST TURBO WIF
    """.split()),
    # Distinguish reference assets from associated governance tokens
    # such as ENA, SKY and STABLE. Gold and wrapped assets can move in USD.
    # https://docs.ethena.fi/  https://www.stable.xyz/whitepaper.pdf
    # https://docs.paxos.com/guides/stablecoin/paxg  https://gold.tether.to/faq
    # FRAX is ambiguous after the FXS migration. Only frxUSD is included.
    # https://docs.frax.com/protocol/frax/overview
    "stable": frozenset("""
        AED AEUR ARS AUD AUSD BETH BIDR BNSOL BRL BTCB BUSD CAD CBETH CHF CNY COP CZK
        DAI EUR EURC EURI EURT FDUSD FRXUSD GBP GUSD HKD HUF IDR IDRT INR JPY KRW KZT
        MXN NGN NZD OUSG PAXG PHP PLN PYUSD RLUSD RON RUB SAR SEK SGD STETH SUSDE
        SUSDS TRY TUSD U UAH USD USD0 USD1 USDC USDD USDE USDG USDP USDS USDT USDT0
        USDTB USDY UST USTC VND WBETH WBTC WETH WSTETH XAUT XUSD ZAR
    """.split()),
}

_TEAM_BY_BASE = {
    symbol: team for team, symbols in _SYMBOLS.items() for symbol in symbols
}


def team_for(base: str) -> str:
    """Look up a base asset symbol, never infer a category from a pair name."""
    if not isinstance(base, str):
        return "other"
    symbol = base.strip()
    return _TEAM_BY_BASE.get(symbol.upper(), "other") if symbol.isascii() else "other"
