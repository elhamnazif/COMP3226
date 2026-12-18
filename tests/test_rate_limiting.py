"""Offline mechanism tests. No Docker, Juice Shop, or Cloudflare calls."""
import asyncio
import base64
import csv
import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
import config
import prototype as proxy
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from limiter import AdmissionLimiter as Limiter
from session import session_id

def rate_limit_key(request):
    return f"ip-{request.remote or 'unknown'}"


class BucketTests(unittest.TestCase):
    def new(self, **kwargs):
        self.now = 100.0
        defaults = dict(rate=2.0, burst=3, min_rate=.5, adaptive=False,
                        idle_ttl=100, max_keys=10, clock=lambda: self.now)
        defaults.update(kwargs)
        return Limiter(**defaults)

    def test_burst_refill_and_retry(self):
        limiter = self.new()
        self.assertEqual([limiter.check("a").allowed for _ in range(4)], [True,True,True,False])
        self.assertEqual(limiter.check("a").retry_after, 1)
        self.now += .5
        self.assertTrue(limiter.check("a").allowed)

    def test_rejections_do_not_build_debt(self):
        limiter = self.new(burst=1)
        limiter.check("a")
        for _ in range(1000):
            self.assertFalse(limiter.check("a").allowed)
        self.now += .5
        self.assertTrue(limiter.check("a").allowed)

    def test_keys_independent_and_capacity_bounded(self):
        limiter = self.new(burst=1, max_keys=2)
        self.assertTrue(limiter.check("a").allowed)
        self.assertTrue(limiter.check("b").allowed)
        self.assertEqual(limiter.check("c").reason, "capacity")
        self.assertEqual(len(limiter.buckets), 2)

    def test_expiry_and_invalid_configuration(self):
        limiter = self.new(burst=1, idle_ttl=2, max_keys=1)
        limiter.check("a")
        self.now += 2
        self.assertTrue(limiter.check("b").allowed)
        with self.assertRaises(ValueError):
            self.new(idle_ttl=1)
        with self.assertRaises(ValueError):
            self.new(rate=0)

    def test_adaptation_and_previous_rate(self):
        limiter = self.new(burst=1, adaptive=True)
        self.assertEqual(limiter.check("a", 1).rate, .5)
        self.now += 1
        decision = limiter.check("a", 0)
        self.assertFalse(decision.allowed)  # only .5 token earned at prior rate
        self.assertEqual(decision.rate, 2)
        self.now += .25
        self.assertTrue(limiter.check("a", 0).allowed)

    def test_untrusted_client_identity_ignored(self):
        def forged(user):
            payload = base64.urlsafe_b64encode(json.dumps({"data":{"id":user}}).encode()).decode().rstrip("=")
            return "x."+payload+".fake-signature"
        class Request:
            remote = "192.0.2.1"
            headers = {"Authorization":"Bearer "+forged(1), "X-Forwarded-For":"192.0.2.2"}
            cookies = {"token":"fake"}
        request = Request()
        before = rate_limit_key(request)
        request.headers = {"Authorization":"Bearer "+forged(999), "X-Forwarded-For":"192.0.2.9"}
        self.assertEqual(before, rate_limit_key(request))
        self.assertEqual(before, "ip-192.0.2.1")


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.settings = patch.multiple(config, RATE_LIMIT=True, CAPTCHA=True,
            SCORING=False, BLOCK=False, CHECKOUT_GUARD=False, CAPTCHA_ALWAYS=True,
            LOG_DIR=Path(self.temp.name), EVIDENCE_RUN_ID="offline-test")
        self.settings.start()
        self.bucket_patch = patch.object(proxy, "ip_limiter", Limiter(
            rate=1e-6, burst=2, min_rate=1e-6, adaptive=False,
            idle_ttl=3000000, max_keys=10))
        self.bucket_patch.start()
        self.verify = patch.object(proxy.captcha, "verify_turnstile", new_callable=AsyncMock)
        self.verify_mock = self.verify.start()
        self.verify_mock.return_value = False
        self.forward = patch.object(proxy, "forward", new_callable=AsyncMock)
        self.forward_mock = self.forward.start()
        self.forward_mock.side_effect = lambda request, body: web.json_response({"ok":True})
        app = web.Application()
        app.cleanup_ctx.append(proxy.setup)
        app.router.add_route("*", "/{tail:.*}", proxy.handle)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.forward.stop()
        self.verify.stop()
        self.bucket_patch.stop()
        self.settings.stop()
        self.temp.cleanup()

    async def request_status(self, method, path, **kwargs):
        async with self.client.request(method, path, **kwargs) as response:
            await response.read()
            return response.status, dict(response.headers)

    async def test_failed_captcha_consumes_budget_and_then_stops_verification(self):
        statuses = []
        for _ in range(3):
            status, headers = await self.request_status("POST", "/rest/basket/1/checkout")
            statuses.append(status)
        self.assertEqual(statuses, [403,403,429])
        self.assertGreaterEqual(int(headers["Retry-After"]), 1)
        self.assertEqual(self.verify_mock.await_count, 2)
        self.forward_mock.assert_not_awaited()

    async def test_successful_captcha_does_not_reset_budget(self):
        self.verify_mock.return_value = True
        statuses = [(await self.request_status("POST", "/rest/basket/1/checkout"))[0] for _ in range(3)]
        self.assertEqual(statuses, [200,200,429])
        self.assertEqual(self.verify_mock.await_count, 2)

    async def test_concurrent_requests_only_admit_burst(self):
        statuses = await asyncio.gather(*[
            self.request_status("GET", "/rest/admin/application-version") for _ in range(30)])
        self.assertEqual(sum(s[0] == 200 for s in statuses), 2)
        self.assertEqual(sum(s[0] == 429 for s in statuses), 28)

    async def test_disabled_limit_and_static_assets(self):
        for _ in range(5):
            self.assertEqual((await self.request_status("GET", "/"))[0], 200)
        config.RATE_LIMIT = False
        for _ in range(5):
            self.assertEqual((await self.request_status("GET", "/api/Quantitys/"))[0], 200)

    async def test_csv_correlation_and_policy(self):
        request_id = str(uuid.uuid4())
        status, headers = await self.request_status("GET", "/rest/admin/application-version",
            headers={"X-Request-ID":request_id})
        self.assertEqual(headers["X-Request-ID"], request_id)
        path = next(Path(self.temp.name).glob("*.csv"))
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(rows[-1]["request_id"], request_id)
        self.assertEqual(rows[-1]["run_id"], "offline-test")
        self.assertEqual(rows[-1]["rate_limit_checked"], "1")
        self.assertEqual(int(rows[-1]["status"]), status)

    async def test_upstream_failure_logged(self):
        self.forward.stop()
        self.forward = patch.object(config, "UPSTREAM", "http://127.0.0.1:1")
        self.forward.start()
        self.assertEqual((await self.request_status("GET", "/rest/admin/application-version"))[0], 502)


if __name__ == "__main__":
    unittest.main()
