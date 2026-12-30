"""Offline build fixtures. No private keys, signatures, network or live state."""
import base64
import copy
import struct
import unittest

from solders.pubkey import Pubkey
from solders.instruction import Instruction

from live.routes import (ASSOCIATED, COMPUTE, DEX_PROGRAM, EVENT, JUPITER, SYSTEM,
                         TOKEN_PROGRAM, USDC, WSOL, ata, parse_build)

# Jupiter's published taker example. Only the public key is needed.
OWNER = "GkwFnmMDvn3HGMpJpWBg8tgJxr3NxNvg3AXxvXVPbRGJ"
JUP = "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"
AMM = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
AMM_AUTHORITY = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"
TOKEN22 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
SHARED = "GGztQqQ6pCPaJQnNpXBgELr5cs3WwDakRbh1iEMzjgSJ"  # authority index 0
# Half a USDC in atomic units, the smallest entry at par.
START = 500_000
END = 128_244_375
COST = 75


def address(number):
    # Stand-ins for opaque pool addresses. No key pair is created.
    return str(Pubkey.from_bytes(bytes([number]) * 32))


def meta(key, writable=False, signer=False):
    return {"pubkey": key, "isWritable": writable, "isSigner": signer}


def raw(program, data, accounts):
    return {"programId": program, "accounts": accounts,
            "data": base64.b64encode(data).decode("ascii")}


def setup(dst):
    return raw(ASSOCIATED, b"\x01", [
        meta(OWNER, True, True), meta(ata(OWNER, dst), True), meta(OWNER),
        meta(dst), meta(SYSTEM), meta(TOKEN_PROGRAM)])


def venue(kind, number, user, start, end):
    source, dest = meta(ata(user, start), True), meta(ata(user, end), True)
    pool = meta(address(number), True)
    one, two, three = (meta(address(n), True) for n in (101, 102, 103))
    if kind == 105:
        return [meta(AMM), meta(TOKEN_PROGRAM), pool, meta(AMM_AUTHORITY),
                one, two, source, dest, meta(user)]
    if kind == 26:
        return [meta(DEX_PROGRAM["Raydium CLMM"]), meta(user), meta(address(90)), pool,
                source, dest, one, two, three, meta(TOKEN_PROGRAM), meta(address(70), True),
                meta(JUPITER)]
    if kind == 46:
        return [meta(DEX_PROGRAM["Raydium CP"]), meta(user),
                meta("GpMZbSM2GgvTKHJirzeGfMFoaZ8UR2X7F4v8vHTvxFbL"), meta(address(90)),
                pool, source, dest, one, two, meta(TOKEN_PROGRAM), meta(TOKEN_PROGRAM),
                meta(start), meta(end), three]
    if kind in (193, 194):
        base, quote = (end, start) if kind == 193 else (start, end)
        prog = DEX_PROGRAM["Pump.fun Amm"]
        return [meta(prog), pool, meta(user, True),
                meta("ADyA8hdefvWN2dbGGWFotbzWxrAvLW83WG6QCVXvJKqw"), meta(base), meta(quote),
                meta(ata(user, base), True), meta(ata(user, quote), True), one, two,
                meta(TOKEN_PROGRAM), meta(TOKEN_PROGRAM), meta(SYSTEM), three,
                meta(address(86)), meta(address(87), True),
                meta("GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR"), meta(prog),
                meta(user, True, True), meta(JUPITER)]
    raise AssertionError(kind)


def fixture(shared=True, tags=(105,), sell=False, split=False, pool_ids=None):
    src, dst = (JUP, USDC) if sell else (USDC, JUP)
    user = SHARED if shared else OWNER
    base = [meta(OWNER, signer=True), meta(ata(OWNER, src), True)]
    if shared:
        base = [meta(SHARED), *base, meta(ata(SHARED, src), True), meta(ata(SHARED, dst), True)]
    base.extend([meta(ata(OWNER, dst), True), meta(src), meta(dst),
                 meta(TOKEN_PROGRAM), meta(TOKEN_PROGRAM)])
    if not shared:
        base.append(meta(JUPITER))
    base.extend((meta(EVENT), meta(JUPITER)))
    prefix = bytes.fromhex("d19853937cfed8e900" if shared else "bb64facc31c4af14")
    data = prefix + struct.pack("<QQHHHI", START, END, COST, 0, 0, len(tags))
    plan = []
    if split and len(tags) == 2:
        hops = [(src, dst, START//2, END//2, 5000, 0, 2),
                (src, dst, START//2, END-END//2, 5000, 0, 2)]
    elif split:
        hops = [(src, WSOL, START//2, 10, 5000, 0, 2),
                (src, WSOL, START//2, 20, 5000, 0, 2),
                (WSOL, dst, 30, END, 10000, 2, 3)]
    elif len(tags) == 1:
        hops = [(src, dst, START, END, 10000, 0, 1)]
    else:
        hops = [(src, WSOL, START, 30, 10000, 0, 1), (WSOL, dst, 30, END, 10000, 1, 2)]
    labels = {105: "Raydium", 26: "Raydium CLMM", 46: "Raydium CP",
              193: "Pump.fun Amm", 194: "Pump.fun Amm"}
    ids = range(10, 10 + len(tags)) if pool_ids is None else pool_ids
    for n, kind, (a, b, x, y, bps, start, finish) in zip(ids, tags, hops, strict=True):
        plan.append({"bps": bps, "percent": bps / 100,
                     "swapInfo": {"label": labels[kind], "ammKey": address(n),
                                  "inputMint": a, "outputMint": b,
                                  "inAmount": str(x), "outAmount": str(y)}})
        data += bytes([kind]) + (b"\x00" if kind in (193, 194) else b"")
        data += struct.pack("<HBB", bps, start, finish)
        base.extend(venue(kind, n, user, a, b))
    return {"transactionVersion": 0, "inputMint": src, "outputMint": dst, "swapMode": "ExactIn",
            "inAmount": str(START), "outAmount": str(END), "otherAmountThreshold": "127282543",
            "slippageBps": COST, "priceImpactPct": "0.00084", "routePlan": plan,
            "addressesByLookupTableAddress": {address(77): [address(20)]},
            "setupInstructions": [setup(dst)] + ([setup(WSOL)] if len(tags) > 1 and not shared else []),
            "cleanupInstruction": None, "tipInstruction": None, "otherInstructions": [],
            "computeBudgetInstructions": [raw(COMPUTE, b"\x03" + bytes(8), [])],
            "swapInstruction": raw(JUPITER, data, base)}


def validate(obj, owner=OWNER, inp=USDC, out=JUP, amount=START, bps=COST):
    return parse_build(obj, owner, inp, out, amount, bps)


def modify(obj, path, value):
    obj = copy.deepcopy(obj)
    pos = obj
    for key in path[:-1]:
        pos = pos[key]
    pos[path[-1]] = value
    return obj


class RouteTests(unittest.TestCase):
    def test_exact_in_header_amount_rounding_and_lookup_addresses(self):
        obj = fixture()
        result = validate(obj)
        self.assertIsInstance(result.swap, Instruction)
        self.assertEqual((result.minimum, result.out_amount, result.impact),
                         (127_282_543, END, .00084))
        self.assertEqual(result.lookups, (address(77),))
        self.assertEqual(result.candidate_pools, {address(10)})
        self.assertEqual(len(result.setup), 1)
        self.assertEqual(str(result.setup[0].accounts[1].pubkey), ata(OWNER, JUP))
        # Never consume provider-supplied lookup addresses or its compute price.
        obj["addressesByLookupTableAddress"][address(77)][0] = OWNER
        obj["computeBudgetInstructions"] = [raw(COMPUTE, b"\x03" + b"\xff"*8, [])]
        self.assertEqual(result, validate(obj))

    def test_either_direction_and_closed_set_of_supported_venues(self):
        for shared in (True, False):
            for sell in (True, False):
                for tags in ((105,), (26,), (46,), (105, 46), (26, 26, 46)):
                    with self.subTest(tags=tags, sell=sell, shared=shared):
                        obj = fixture(shared, tags, sell, split=len(tags) == 3)
                        result = validate(obj, inp=obj["inputMint"], out=obj["outputMint"])
                        self.assertEqual(len(result.setup), 1 if shared or len(tags) == 1 else 2)
        validate(fixture(False, (26, 193)))
        validate(fixture(False, (194, 105), True), inp=JUP, out=USDC)

    def test_all_candidate_pools_bound_to_steps_ignoring_only_wsol_bridges(self):
        for sell in (True, False):
            src, dst = (JUP, USDC) if sell else (USDC, JUP)
            for tags, split, pools in [
                ((105, 46), False, (10,) if sell else (11,)),
                ((105, 46), True, (10, 11)),
                ((105, 46, 26), True, (10, 11) if sell else (12,)),
            ]:
                with self.subTest(sell=sell, tags=tags, split=split):
                    route = validate(fixture(True, tags, sell, split), inp=src, out=dst)
                    self.assertEqual(route.candidate_pools, frozenset(map(address, pools)))

    def test_mismatched_order_input_mint_amount_and_limits(self):
        for kwargs in ({"owner": address(30)}, {"inp": JUP}, {"out": address(90)},
                       {"amount": START+1}, {"amount": float(START)}, {"bps": 101},
                       {"bps": False}, {"bps": 0}, {"owner": SYSTEM}, {"owner": SHARED}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                validate(fixture(), **kwargs)

    def test_untrusted_quote_and_envelope_fields(self):
        changes = {"transactionVersion": (1, "0", False), "inputMint": (JUP,),
                   "outputMint": (WSOL,), "inAmount": (f"0{START}", "1", START, -1, "999"*500),
                   "outAmount": ("0", "1", str(2**64)), "slippageBps": (75., 101),
                   "swapMode": ("ExactOut",), "otherAmountThreshold": ("127282542", "127282544"),
                   "priceImpactPct": ("1", "-0.01001", "nan", "0.0001e1", "Inf", None, False),
                   "tipInstruction": ({},), "otherInstructions": ([setup(JUP)],),
                   "cleanupInstruction": (setup(JUP),), "routePlan": (None, [], [{}]*7),
                   "computeBudgetInstructions": ([setup(JUP)], [raw(COMPUTE, b"\x01", [])]),
                   "addressesByLookupTableAddress": ({"bad": [OWNER]}, {OWNER: [JUP]*257},
                                                    {address(i): [OWNER] for i in range(20)})}
        for key, values in changes.items():
            for value in values:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    validate(fixture() | {key: value})

    def test_malformed_or_tampered_raw_instruction_bytes(self):
        obj = fixture()
        data = base64.b64decode(obj["swapInstruction"]["data"])
        for i in range(len(data)):
            with self.subTest(byte=i), self.assertRaises(ValueError):
                tampered = data[:i] + bytes([data[i] ^ 1]) + data[i+1:]
                validate(modify(obj, ["swapInstruction","data"], base64.b64encode(tampered).decode()))
        for data in ("", "@@", "AA==", "a"*600, base64.b64encode(data+b"x").decode()):
            with self.subTest(data=data), self.assertRaises(ValueError):
                validate(modify(obj, ["swapInstruction","data"], data))

    def test_header_privileges_destination_and_account_substitution(self):
        for shared in (True, False):
            obj = fixture(shared)
            accounts = obj["swapInstruction"]["accounts"]
            for i, row in enumerate(accounts):
                for field in ("isSigner", "isWritable"):
                    with self.subTest(shared=shared, i=i, field=field), self.assertRaises(ValueError):
                        validate(modify(obj, ["swapInstruction","accounts",i,field], not row[field]))
                with self.subTest(shared=shared, i=i), self.assertRaises(ValueError):
                    # No privileged public key is valid in an opaque pool slot.
                    replacement = TOKEN22 if row["pubkey"] == OWNER else OWNER
                    validate(modify(obj, ["swapInstruction","accounts",i,"pubkey"], replacement))
            for bad in (accounts[:-1], accounts + [meta(address(30))], [meta(OWNER)]*129):
                with self.assertRaises(ValueError):
                    validate(modify(obj, ["swapInstruction", "accounts"], bad))
            with self.assertRaises(ValueError):
                validate(modify(obj, ["swapInstruction","programId"], SYSTEM))

    def test_refuse_unexpected_or_duplicate_ata_setup(self):
        obj = fixture(False, (26,193))
        for rows in ([setup(USDC)], [setup(JUP), setup(JUP)], [setup(address(11))],
                     [raw(SYSTEM, b"\x01", [])], [setup(WSOL), setup(WSOL), setup(JUP)]):
            with self.assertRaises(ValueError):
                validate(obj | {"setupInstructions": rows})
        for key, value in [(["data"],"AA=="), (["accounts",1,"pubkey"], OWNER),
                           (["accounts",0,"isSigner"], False), (["accounts",5,"pubkey"],TOKEN22)]:
            with self.assertRaises(ValueError):
                validate(modify(obj, ["setupInstructions",0,*key],value))
        with self.assertRaises(ValueError):
            validate(fixture() | {"setupInstructions":[setup(WSOL)]})

    def test_route_plan_rejects_wrong_pair_or_conservation_failure(self):
        obj = fixture(False, (26,26,193), split=True)
        for path, value in [([0,"bps"], 100), ([2,"swapInfo","inputMint"], USDC),
                            ([1,"swapInfo","outputMint"], address(60)), ([1,"swapInfo","outAmount"], "21"),
                            ([0,"swapInfo","inAmount"], "1"), ([0,"swapInfo","ammKey"], address(6)),
                            ([0,"swapInfo","label"], "Raydium CP")]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate(modify(obj, ["routePlan",*path],value))

    def test_refuse_account_closure_or_extra_pump_signer(self):
        obj = fixture(False, (26,193))
        data = bytearray(base64.b64decode(obj["swapInstruction"]["data"]))
        data[-5] = 1
        with self.assertRaises(ValueError):
            validate(modify(obj, ["swapInstruction","data"], base64.b64encode(data).decode()))
        with self.assertRaises(ValueError):
            validate(modify(obj, ["swapInstruction","accounts",-2,"pubkey"], address(8)))

    def test_mismatched_split_amounts_even_when_total_reconciles(self):
        obj = fixture(False, (26, 26, 193), split=True)
        obj["routePlan"][0]["swapInfo"]["inAmount"] = str(START // 2 + 50)
        obj["routePlan"][1]["swapInfo"]["inAmount"] = str(START // 2 - 50)
        with self.assertRaises(ValueError):
            validate(obj)

    def test_opaque_vault_collision_unknown_instruction_and_precision_boundary(self):
        obj = fixture()
        with self.assertRaises(ValueError):
            validate(modify(obj, ["swapInstruction","accounts",17,"pubkey"], address(101)))
        with self.assertRaises(ValueError):
            validate(obj | {"preInstructions": [setup(JUP)]})
        with self.assertRaises(ValueError):
            validate(obj | {"priceImpactPct": "0.010000000000000000000000000000001"})
        self.assertEqual(validate(obj | {"priceImpactPct": "0.01"}).impact, .01)

    def test_malformed_provider_shapes_fail_closed(self):
        for bad in (None, 1, {}, "other", {"x": True}, [], False):
            with self.assertRaises(ValueError):
                validate(bad)
        for key in fixture():
            obj = fixture()
            del obj[key]
            if key in ("tipInstruction", "cleanupInstruction", "otherInstructions", "computeBudgetInstructions"):
                self.assertEqual(validate(obj).out_amount, END)
            else:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    validate(obj)


if __name__ == "__main__":
    unittest.main()
