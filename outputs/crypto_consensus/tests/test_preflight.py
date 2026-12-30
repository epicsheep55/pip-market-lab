"""No network, signing, private key, user account, or running process is used."""
import asyncio
import base64
import unittest
from dataclasses import replace

from solders.address_lookup_table_account import ID as TABLE_PROGRAM, LookupTableMeta
from solders.compute_budget import set_compute_unit_limit, set_compute_unit_price
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.message import MessageV0, to_bytes_versioned
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.token.state import TokenAccount, TokenAccountState
from solders.transaction import VersionedTransaction

from live.preflight import CU_LIMIT, CU_PRICE, GAS_RESERVE, PreflightError, preflight
from live.routes import SYSTEM, TOKEN_PROGRAM, USDC, WSOL, ata
from tests.test_routes import OWNER, START, END, JUP, address, fixture, validate

RENT = 754_475
FEE = 21_000
# Fixed snapshot for offline tests. Includes 0.01 SOL inside the $10 total.
SOL_USD = 59.66
SOL = 10_000_000
CASH = 9_403_400
HASH = Hash.from_bytes(bytes([235]) * 32)
pub = Pubkey.from_string


def account(owner, lamports, data=b""):
    return dict(owner=str(owner), lamports=lamports, executable=False,
                data=[base64.b64encode(data).decode("ascii"), "base64"], space=len(data))


def token(mint, amount, owner=OWNER, state=TokenAccountState.Initialized, delegate=None,
          delegated=0, close=None):
    native = RENT if mint == WSOL else None
    body = TokenAccount(pub(mint), pub(owner), amount, delegate, state, native, delegated, close)
    return account(TOKEN_PROGRAM, RENT + (amount if native else 0), bytes(body))


def table(**meta):
    # Canonical Solana ALT bytes, including a pool address not present in the API array.
    header = (b"\x01\x00\x00\x00" + bytes(LookupTableMeta(**meta))).ljust(56, b"\0")
    return account(TABLE_PROGRAM, RENT, header + bytes(pub(address(10))))


def holding(mint, raw):
    return dict(account=ata(OWNER, mint), raw=raw, decimals=9)


def response(slot, value):
    return dict(context=dict(slot=slot), value=value)


class FakeRPC:
    def __init__(self, sell=False, intermediate=False):
        self.calls = []
        self.src, self.dst = (JUP, USDC) if sell else (USDC, JUP)
        payload = fixture(shared=not intermediate, tags=(105, 46) if intermediate else (105,),
                          sell=sell)
        self.route = validate(payload, inp=self.src, out=self.dst)
        tokens = {JUP: holding(JUP, START)} if sell else {}
        self.balances = dict(lamports=SOL, slot=101, usdc=CASH, tokens=tokens)
        self.initial = [account(SYSTEM, SOL), token(JUP, START) if sell else token(USDC, CASH),
                        token(USDC, CASH) if sell else None, None, table()]
        other = {str(a.pubkey) for a in self.route.swap.accounts if a.is_writable}
        other -= {OWNER, ata(OWNER, USDC), ata(OWNER, JUP), ata(OWNER, WSOL)}
        self.initial.extend(account(address(95), RENT) for _ in other)
        self.rent = (int(not sell) + int(intermediate)) * RENT
        self.after = [account(SYSTEM, SOL - FEE - self.rent),
                      token(JUP, 0) if sell else token(USDC, CASH - START),
                      token(USDC, CASH + END) if sell else token(JUP, END),
                      token(WSOL, 0) if intermediate else None]
        self.sim = dict(err=None, accounts=self.after, unitsConsumed=200_000, fee=FEE)
        self.results = {
            "getMultipleAccounts": response(103, self.initial),
            "getMinimumBalanceForRentExemption": RENT,
            "getLatestBlockhash": response(135, dict(blockhash=str(HASH), lastValidBlockHeight=250)),
            "getFeeForMessage": response(136, FEE),
            "simulateTransaction": response(137, self.sim),
            "getBlockHeight": 105,
        }

    async def call(self, method, params):
        self.calls.append((method, params))
        return self.results[method]

    async def prepare(self):
        return await preflight(self, OWNER, self.route, self.balances, self.src, self.dst, START)


class PreflightTests(unittest.IsolatedAsyncioTestCase):
    async def denied(self, rpc):
        with self.assertRaises(PreflightError):
            await rpc.prepare()

    async def test_real_message_with_placeholder_signature_and_verified_lookup(self):
        rpc = FakeRPC()
        checked = await rpc.prepare()
        self.assertEqual((checked.fee, checked.rent, checked.output, checked.slot, checked.last_height),
                         (FEE, RENT, END, 137, 250))
        self.assertIsInstance(checked.message, MessageV0)
        self.assertEqual(checked.message.header.num_required_signatures, 1)
        self.assertEqual(checked.message.account_keys[0], pub(OWNER))
        self.assertEqual(checked.message.recent_blockhash, HASH)
        lookup, = checked.message.address_table_lookups
        self.assertEqual(lookup.account_key, pub(address(77)))
        self.assertEqual(bytes(lookup.writable_indexes), b"\0")
        self.assertNotIn(pub(address(10)), checked.message.account_keys)
        self.assertEqual(checked.message.instructions[0].data, set_compute_unit_limit(CU_LIMIT).data)
        self.assertEqual(checked.message.instructions[1].data, set_compute_unit_price(CU_PRICE).data)
        calls = dict(rpc.calls)
        self.assertEqual(set(calls), set(rpc.results))
        msg = base64.b64decode(calls["getFeeForMessage"][0], validate=True)
        self.assertEqual(msg, to_bytes_versioned(checked.message))
        wire, config = calls["simulateTransaction"]
        decoded = base64.b64decode(wire, validate=True)
        self.assertLessEqual(len(decoded), 1232)
        tx = VersionedTransaction.from_bytes(decoded)
        self.assertEqual(tx.signatures, [Signature.default()])
        self.assertEqual(tx.message, checked.message)
        self.assertIs(config["sigVerify"], False)
        self.assertIs(config["replaceRecentBlockhash"], False)
        self.assertEqual(config["accounts"], {"encoding": "base64", "addresses": [
            OWNER, ata(OWNER, USDC), ata(OWNER, JUP), ata(OWNER, WSOL)]})
        self.assertEqual(config["minContextSlot"], 136)
        self.assertEqual(calls["getBlockHeight"][0]["minContextSlot"], 137)

    async def test_sell_to_existing_usdc_without_rent_and_exact_minimum(self):
        rpc = FakeRPC(sell=True)
        rpc.after[2] = token(USDC, CASH + rpc.route.minimum)
        self.assertEqual((await rpc.prepare()).output, rpc.route.minimum)
        self.assertNotIn("getMinimumBalanceForRentExemption", dict(rpc.calls))

    async def test_wsol_creation_rent_and_existing_wsol_are_exact(self):
        rpc = FakeRPC(intermediate=True)
        self.assertEqual((await rpc.prepare()).rent, 2 * RENT)
        rpc.after[0]["lamports"] += RENT
        rpc.balances["tokens"][WSOL] = holding(WSOL, 908)
        rpc.initial[3] = token(WSOL, 908)
        rpc.after[3] = token(WSOL, 908)
        self.assertEqual((await rpc.prepare()).rent, RENT)
        for row in [token(WSOL, 909), token(WSOL, 907), None, token(WSOL, 908, close=pub(OWNER))]:
            rpc.after[3] = row
            await self.denied(rpc)

    async def test_rejects_missing_unknown_or_inactive_address_tables(self):
        bogus = [None, table(deactivation_slot=5000), table(last_extended_slot=103),
                 table(last_extended_slot=104), table(last_extended_slot_start_index=3),
                 table() | {"owner": SYSTEM}, table() | {"executable": True},
                 account(TABLE_PROGRAM, 1, bytes(88)), account(TABLE_PROGRAM, 0, bytes(88)),
                 account(TABLE_PROGRAM, 1, bytes(87))]
        for row in bogus:
            rpc = FakeRPC()
            rpc.initial[4] = row
            await self.denied(rpc)
            self.assertEqual(len(rpc.calls), 1)

    async def test_protects_both_accounts_and_gas_against_simulated_loss(self):
        for index, row in [
            (0, account(SYSTEM, SOL - RENT - FEE - 1)),
            (0, account(SYSTEM, SOL - RENT - FEE + 1)),
            (0, account(SYSTEM, SOL - RENT - FEE, b"\x01")),
            (0, account(TOKEN_PROGRAM, SOL - RENT - FEE)),
            (1, token(USDC, CASH - START + 1)), (1, token(USDC, CASH - START - 1)),
            (1, None), (2, None), (2, token(JUP, END, owner=address(19))),
            (2, token(JUP, END, delegate=pub(OWNER))), (2, token(JUP, END, delegated=1)),
            (1, token(USDC, CASH - START, close=pub(OWNER))),
            (2, token(JUP, END, state=TokenAccountState.Frozen)),
            (2, token(JUP, END) | {"lamports": RENT + 1}), (2, token(JUP, END) | {"owner": SYSTEM}),
            (2, token(JUP, 127_282_542)), (2, token(USDC, END)), (3, token(WSOL, 0)),
        ]:
            rpc = FakeRPC()
            rpc.after[index] = row
            await self.denied(rpc)

    async def test_rejects_stale_or_unfunded_prior_balances(self):
        for key, value in (("lamports", SOL - 1), ("slot", 104), ("slot", 1),
                           ("usdc", CASH + 1), ("usdc", START - 1), ("usdc", True)):
            rpc = FakeRPC()
            rpc.balances[key] = value
            await self.denied(rpc)
        rpc = FakeRPC()
        rpc.initial[1] = token(USDC, CASH, delegate=pub(OWNER))
        await self.denied(rpc)
        rpc = FakeRPC()
        rpc.initial[2] = token(JUP, 200)
        await self.denied(rpc)
        rpc = FakeRPC()
        rpc.route = replace(rpc.route, setup=())
        await self.denied(rpc)

    async def test_preserves_minimum_sol_reserve(self):
        rpc = FakeRPC()
        rpc.initial[0]["lamports"] = rpc.balances["lamports"] = RENT + FEE + GAS_RESERVE
        rpc.after[0]["lamports"] = GAS_RESERVE
        await rpc.prepare()
        rpc.initial[0]["lamports"] -= 1
        rpc.balances["lamports"] -= 1
        rpc.after[0]["lamports"] -= 1
        await self.denied(rpc)

    async def test_rejects_overpriced_expired_or_inconsistent_rpc_data(self):
        for method, value in [
            ("getBlockHeight", 239), ("getBlockHeight", 20), ("getBlockHeight", True),
            ("getLatestBlockhash", response(135, dict(blockhash=str(Hash.default()), lastValidBlockHeight=250))),
            ("getLatestBlockhash", response(102, dict(blockhash=str(HASH), lastValidBlockHeight=250))),
            ("getFeeForMessage", response(182, FEE)), ("getFeeForMessage", response(130, FEE)),
            ("getFeeForMessage", response(136, None)), ("getFeeForMessage", response(136, True)),
            ("getFeeForMessage", response(136, 50_001)),
            ("getMinimumBalanceForRentExemption", 5_000_001),
            ("getMultipleAccounts", response(103, [])), ("simulateTransaction", {}),
        ]:
            rpc = FakeRPC()
            rpc.results[method] = value
            await self.denied(rpc)
        rpc = FakeRPC()
        rpc.results["getBlockHeight"] = 238  # exactly 12 blocks left
        await rpc.prepare()

    async def test_failed_simulation_inconsistent_or_unavailable_results(self):
        for field, val in [("err", "invalid"), ("accounts", []), ("accounts", None),
                           ("unitsConsumed", None), ("unitsConsumed", CU_LIMIT + 1),
                           ("replacementBlockhash", {}), ("fee", FEE - 1)]:
            rpc = FakeRPC()
            rpc.sim[field] = val
            await self.denied(rpc)

    async def test_rejects_unauthorized_third_asset_writable(self):
        rpc = FakeRPC()
        other = address(123)
        rpc.balances["tokens"][other] = holding(other, 834)
        swap = rpc.route.swap
        accounts = list(swap.accounts)
        accounts[-4] = AccountMeta(pub(ata(OWNER, other)), False, True)
        rpc.route = replace(rpc.route, swap=Instruction(swap.program_id, swap.data, accounts))
        await self.denied(rpc)
        self.assertFalse(rpc.calls)

    async def test_rejects_hidden_wallet_control_of_a_dex_account(self):
        rpc = FakeRPC()
        rpc.initial[-1] = token(JUP, 175, owner=address(97))
        await rpc.prepare()
        for row in [token(JUP, 175), token(JUP, 175, owner=address(97), delegate=pub(OWNER)),
                    token(JUP, 175, owner=address(97), close=pub(OWNER))]:
            rpc.initial[-1] = row
            await self.denied(rpc)

    async def test_resolved_addresses_if_supplied_must_match_actual_tables(self):
        rpc = FakeRPC()
        rpc.sim["loadedAddresses"] = {"writable": [address(10)], "readonly": []}
        await rpc.prepare()
        rpc.sim["loadedAddresses"]["writable"] = [address(20)]
        await self.denied(rpc)

    async def test_rejects_additional_signer_unexpected_setup_and_mismatched_input(self):
        for scenario in ("signer", "setup", "order", "oversize"):
            rpc = FakeRPC()
            swap = rpc.route.swap
            if scenario == "signer":
                extra = AccountMeta(pub(address(47)), True, False)
                swap = Instruction(swap.program_id, swap.data, [*swap.accounts, extra])
                rpc.route = replace(rpc.route, swap=swap)
            elif scenario == "setup":
                rpc.route = replace(rpc.route, setup=(swap,))
            elif scenario == "order":
                rpc.route = replace(rpc.route, out_amount=END + 1)
            else:
                swap = Instruction(swap.program_id, swap.data + bytes(1232), swap.accounts)
                rpc.route = replace(rpc.route, swap=swap)
            await self.denied(rpc)
            self.assertNotIn("simulateTransaction", dict(rpc.calls))

    async def test_provider_errors_do_not_leak_secrets_or_swallow_cancellation(self):
        rpc = FakeRPC()
        async def broken(*args):
            raise ValueError("SENSITIVE_PROVIDER_URL")
        rpc.call = broken
        with self.assertRaises(PreflightError) as error:
            await rpc.prepare()
        self.assertNotIn("SENSITIVE_PROVIDER_URL", str(error.exception))
        async def cancelled(*args):
            raise asyncio.CancelledError
        rpc.call = cancelled
        with self.assertRaises(asyncio.CancelledError):
            await rpc.prepare()


if __name__ == "__main__":
    unittest.main()
