"""Transport refusals must stop before using a response body or a later quote."""
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from live import exchange as ex, provider_notice as labels
from live.admission import Blocked
from tests import test_exchange as f


class Static(TestCase):
    def test_provider_must_be_known(self):
        for bad in ("Jupiter limit", None, {}, "address in URL"):
            self.assertEqual(labels.refusal(bad, 429), "Market provider refused this request")

    def test_no_remote_status_echo(self):
        for bad in ("429", True, 429., "remote text", [], 72733, -1, None):
            self.assertEqual(labels.refusal("Jupiter",bad),
                             "Market provider refused this request. Jupiter returned a non-200 response.")

    def test_untrusted_exit_error_not_echoed(self):
        for text in ("Jupiter limited requests (429).", labels.refusal("Jupiter",429)+"anything",
                     labels.refusal("Kraken",503), [], None):
            self.assertEqual(labels.exit_refusal(text),"The exit quote could not be verified.")

    def test_catalog_is_finite(self):
        for service in ("Kraken","Jupiter"):
            allowed={labels.refusal(service,c) for c in (*labels._REASONS,None)}
            self.assertTrue(all(len(s)<120 and s.isascii()and s.isprintable() for s in allowed))
            for c in range(100,600):
                self.assertIn(labels.refusal(service,c),allowed)


class Refused(IsolatedAsyncioTestCase):
    setUp=f.ExchangeTests.setUp
    orders=f.ExchangeTests.orders
    checked=f.ExchangeTests.checked

    async def test_rate_limit_never_retries(self):
        self.orders(forward=f.reply({'error':'remote response must not be logged'},status=429))
        with self.assertRaises(Blocked)as error:
            await self.checked()
        self.assertEqual(str(error.exception),"Market provider refused this request. Jupiter limited requests (429).")
        self.assertEqual(len(self.requests),1)
        self.preflight.assert_not_awaited()

    async def test_exit_labeled_and_never_used(self):
        self.orders(reverse=f.reply({'error':'private detail'},status=503))
        with self.assertRaises(Blocked)as error:
            await self.checked()
        self.assertEqual(str(error.exception),"Buy blocked. The provider refused the exit quote. Jupiter was unavailable (503).")
        self.assertEqual(len(self.requests),2)
        self.preflight.assert_not_awaited()

    async def test_price_reference_distinct(self):
        self.responses=[f.reply(f.ticker(),status=403)]
        with self.assertRaises(Blocked)as error:
            await ex.reference_prices(self.client)
        self.assertEqual(str(error.exception),"Market provider refused this request. Kraken denied access (403).")
        self.assertEqual(len(self.requests),1)

    async def test_no_redirect(self):
        self.orders(forward=f.reply({},status=302,location="https://example.invalid/"))
        with self.assertRaises(Blocked)as error:
            await self.checked()
        self.assertEqual(str(error.exception),"Market provider refused this request. Jupiter returned a non-200 response.")
        self.assertEqual(len(self.requests),1)
        self.preflight.assert_not_awaited()

    async def test_exact_200_required(self):
        for code in (201,202,204,206,304,400,401,404,422,451,500,502,504):
            self.orders(forward=f.reply(f.build(),status=code))
            before=len(self.requests)
            with self.subTest(status=code),self.assertRaises(Blocked)as error:
                await self.checked()
            self.assertEqual(str(error.exception),labels.refusal("Jupiter",code))
            self.assertEqual(len(self.requests)-before,1)
        self.preflight.assert_not_awaited()

    async def test_quote_path_never_echoes_unknown_reason(self):
        with patch.object(ex,"_get",side_effect=Blocked("remote message")):
            with self.assertRaises(Blocked)as error:
                await ex.route_for(self.client,f.OWNER,f.JUP,f.USDC,f.END,checking_exit=True)
        self.assertEqual(str(error.exception),"Buy blocked. The exit quote could not be verified.")

    async def test_verified_pair_unaffected(self):
        self.orders()
        self.assertEqual((await self.checked()).order,f.BUY)
        self.assertEqual(len(self.requests),2)
        self.preflight.assert_awaited_once()
