"""Independent v3 registration. No producer imports, launch, data or clocks."""
CODE = "067c85ced5323182212efb10d2bcb2ea9f5020070d3544134d0c83f892552944"
PLAN = "700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"
TRIAL = "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"


def expected(*, synthetic=False):
    if type(synthetic) is not bool:
        raise TypeError("synthetic_flag")
    transport = dict(mode="live", execution="real", risk_mode="fixed",
                     cash=10., equity=10., budget=10., connected=False,
                     armed=False, authorized=False, pending=False, funded=False,
                     stale=[], reference_only=True, positions=[], halt_until=0,
                     protective_stops_active=False)
    model = dict(transport, cash=7.4, equity=8., capital=8., capital_exact="8.00",
                 funded=True, risk_mode="balance_no_pause", halt_policy="no_pause",
                 positions=[], stale=[])
    pins = {
        "collector": "205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e",
        "discover": "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c",
        "guard": "43db6617f443854de6108d1de50b77d0ec4b9f87bca404696773c154895f9435",
        "issuer": "2767d2e1f95068a4f9d6ba022761798112fe6c6ee37fc2518bd2127bf26bf4f7",
        "observe": "6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8",
        "route": "8b141236ab377837b889ec6fa33dc4e2fa0769598ba6f10b3bef63ec1fd1b83d",
        "safety": "36d7a4a1913842e9a2167587ac4a84168c565ff9e5bdb82539e07573eb6b3baf",
        "timing": "55d61625b77771b67eb309311207d3ec64a98672645d647ef07590885e01b69e",
    }
    release = dict(trial=TRIAL, code=CODE, plan=PLAN, pins=pins,
                   prior_last_scan=17769, scheduled=["Order"]*12,
                   study="native nominal sixty 1", first=1,
                   profile=model, transport=transport, network_retries=0,
                   scope="no wallet, no fees, no signing")
    if synthetic:
        release["synthetic"] = True
    return release
